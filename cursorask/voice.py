"""Voice agent I/O: microphone capture, OpenAI STT/TTS and playback.

Audio hardware access is optional at runtime. The module imports ``numpy`` and
``sounddevice`` lazily so the rest of CursorAsk, the test suite and the Windows
UI keep working on machines without a microphone or PortAudio.
"""

from __future__ import annotations

import io
import json
import math
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
import wave
from collections import deque
from typing import Callable

SAMPLE_RATE = 16000
BLOCK = 800  # 50 ms
MAX_SECONDS = 15
NO_SPEECH_SECONDS = 7.0
SILENCE_SECONDS = 1.15
CALIBRATION_BLOCKS = 6

_AVAILABLE: bool | None = None


class VoiceError(Exception):
    """A user-presentable voice failure."""


def available() -> bool:
    """Whether the frozen/runtime build can open the microphone."""
    global _AVAILABLE
    if _AVAILABLE is None:
        try:
            import numpy  # noqa: F401
            import sounddevice  # noqa: F401
            _AVAILABLE = True
        except Exception:
            _AVAILABLE = False
    return _AVAILABLE


def clean_for_speech(markdown: str) -> str:
    """Turn a Markdown answer into something pleasant to read aloud."""
    text = markdown or ""
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*•]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\d+[.)]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*_~>|#]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 600:
        cut = text[:600]
        sentence = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        text = cut[:sentence + 1] if sentence > 240 else cut.rsplit(" ", 1)[0] + "…"
    return text


def _pcm16_wav(samples, sample_rate: int) -> bytes:
    import numpy as np
    audio = np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0)
    pcm = (audio * 32767.0).astype("<i2").tobytes()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm)
    return buffer.getvalue()


def _decode_wav(data: bytes):
    import numpy as np
    with wave.open(io.BytesIO(data), "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
    if width == 2:
        audio = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 4:
        audio = np.frombuffer(frames, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise VoiceError("The generated audio used an unsupported sample format.")
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    return rate, audio


def _multipart(fields: dict[str, str], filename: str, content: bytes,
               content_type: str) -> tuple[bytes, str]:
    boundary = "----CursorAsk" + secrets.token_hex(12)
    body = bytearray()
    for name, value in fields.items():
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body.extend(str(value).encode("utf-8"))
        body.extend(b"\r\n")
    body.extend(f"--{boundary}\r\n".encode())
    body.extend(
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode())
    body.extend(f"Content-Type: {content_type}\r\n\r\n".encode())
    body.extend(content)
    body.extend(f"\r\n--{boundary}--\r\n".encode())
    return bytes(body), boundary


def _http_error(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read(8192).decode("utf-8", "replace")
    except Exception:
        raw = ""
    detail = ""
    try:
        data = json.loads(raw)
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            detail = str(err.get("message") or err)
        elif isinstance(err, str):
            detail = err
        elif isinstance(data, dict):
            detail = str(data.get("message") or data.get("detail") or "")
    except (ValueError, AttributeError):
        detail = raw.strip()
    if exc.code in (401, 403):
        base = "OpenAI rejected the API key for voice. Check it in Settings."
    elif exc.code == 429:
        base = "OpenAI is rate-limiting voice requests. Try again shortly."
    else:
        base = f"Voice request failed (HTTP {exc.code})."
    return f"{base}\n\n{detail}" if detail else base


def transcribe(wav_data: bytes, api_key: str, *, model: str,
               base_url: str, language: str = "") -> str:
    if not api_key:
        raise VoiceError("Voice needs an OpenAI API key. Add one in Settings.")
    fields = {"model": model, "response_format": "json"}
    if language:
        fields["language"] = language
    body, boundary = _multipart(fields, "audio.wav", wav_data, "audio/wav")
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/audio/transcriptions",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "CursorAsk/1.2",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            raw = response.read(2_000_000)
    except urllib.error.HTTPError as exc:
        raise VoiceError(_http_error(exc)) from exc
    except urllib.error.URLError as exc:
        raise VoiceError(f"Couldn't reach OpenAI speech-to-text. ({exc.reason})") from exc
    except (TimeoutError, OSError) as exc:
        raise VoiceError(f"Speech-to-text timed out. ({exc})") from exc
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
        text = str(data.get("text") or "").strip()
    except (ValueError, AttributeError) as exc:
        raise VoiceError("OpenAI returned an unreadable transcription.") from exc
    if not text:
        raise VoiceError("I didn't hear any words. Try again a little closer to the mic.")
    return text


def synthesize(text: str, api_key: str, *, model: str, voice: str,
               base_url: str) -> bytes:
    if not api_key:
        raise VoiceError("Voice needs an OpenAI API key. Add one in Settings.")
    payload = json.dumps({
        "model": model,
        "voice": voice or "nova",
        "input": text,
        "response_format": "wav",
    }).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/audio/speech",
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "CursorAsk/1.2",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            data = response.read(16_000_000)
    except urllib.error.HTTPError as exc:
        raise VoiceError(_http_error(exc)) from exc
    except urllib.error.URLError as exc:
        raise VoiceError(f"Couldn't reach OpenAI text-to-speech. ({exc.reason})") from exc
    except (TimeoutError, OSError) as exc:
        raise VoiceError(f"Text-to-speech timed out. ({exc})") from exc
    if not data.startswith(b"RIFF"):
        raise VoiceError("OpenAI returned an unsupported speech audio format.")
    return data


class VoiceRecorder:
    """Record from the default microphone until speech ends or Stop is pressed."""

    def __init__(self, on_level: Callable[[float], None],
                 on_done: Callable[[bytes, float], None],
                 on_error: Callable[[str], None], *,
                 max_seconds: int = MAX_SECONDS):
        self._on_level = on_level
        self._on_done = on_done
        self._on_error = on_error
        self._max_seconds = max(3, min(30, int(max_seconds)))
        self._stop_event = threading.Event()
        self._cancel_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if self.running:
            return
        self._thread = threading.Thread(target=self._run, name="CursorAskVoice",
                                        daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def cancel(self) -> None:
        self._cancel_event.set()
        self._stop_event.set()

    def _run(self) -> None:
        try:
            import numpy as np
            import sounddevice as sd
        except Exception as exc:
            self._on_error(
                "Voice capture needs numpy and sounddevice in this build. "
                f"({exc})")
            return
        rate = SAMPLE_RATE
        try:
            sd.check_input_settings(samplerate=rate, channels=1, dtype="float32")
        except Exception:
            rate = 44100
        blocks: list = []
        pre: deque = deque(maxlen=6)
        noise: list[float] = []
        speech_started = False
        last_voice = 0.0
        last_level = 0.0
        started_at = time.monotonic()
        try:
            with sd.InputStream(samplerate=rate, channels=1, dtype="float32",
                                blocksize=BLOCK) as stream:
                for _ in range(CALIBRATION_BLOCKS):
                    data, _overflow = stream.read(BLOCK)
                    pre.append(data.copy())
                    noise.append(float(np.sqrt(np.mean(data * data))))
                threshold = max(0.007, (sum(noise) / max(1, len(noise))) * 2.6)
                while not self._stop_event.is_set():
                    data, _overflow = stream.read(BLOCK)
                    rms = float(np.sqrt(np.mean(data * data)))
                    now = time.monotonic()
                    if now - last_level > 0.06:
                        last_level = now
                        self._on_level(min(1.0, max(0.0, rms * 9.0)))
                    if rms >= threshold:
                        if not speech_started:
                            speech_started = True
                            blocks.extend(block for block in pre)
                        blocks.append(data.copy())
                        last_voice = now
                    elif speech_started:
                        blocks.append(data.copy())
                        if now - last_voice >= SILENCE_SECONDS:
                            break
                    else:
                        pre.append(data.copy())
                        if now - started_at >= NO_SPEECH_SECONDS:
                            break
                    if now - started_at >= self._max_seconds:
                        break
        except Exception as exc:
            if not self._cancel_event.is_set():
                self._on_error(
                    "Couldn't use the microphone. Check microphone permission "
                    f"and the input device. ({exc})")
            return
        if self._cancel_event.is_set():
            return
        if not speech_started or not blocks:
            if not self._stop_event.is_set():
                self._on_error(
                    "I didn't hear anything. Allow microphone access and try again.")
            else:
                self._on_error("I didn't catch any speech. Try again.")
            return
        try:
            samples = np.concatenate(blocks, axis=0).reshape(-1)
            wav = _pcm16_wav(samples, rate)
            self._on_done(wav, len(samples) / float(rate))
        except Exception as exc:
            self._on_error(f"Couldn't prepare the recording. ({exc})")


class SpeechPlayer:
    """Play WAV speech on the default output device."""

    def __init__(self, on_error: Callable[[str], None] | None = None):
        self._on_error = on_error
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def speak(self, wav_data: bytes) -> None:
        self.stop()
        self._stop.clear()
        self._thread = threading.Thread(target=self._play, args=(wav_data,),
                                        name="CursorAskSpeech", daemon=True)
        self._thread.start()

    def _play(self, wav_data: bytes) -> None:
        try:
            import sounddevice as sd
            rate, audio = _decode_wav(wav_data)
            if self._stop.is_set():
                return
            sd.play(audio, rate)
            sd.wait()
        except Exception as exc:
            if not self._stop.is_set() and self._on_error:
                self._on_error(f"Couldn't play the spoken answer. ({exc})")

    def stop(self) -> None:
        self._stop.set()
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass
