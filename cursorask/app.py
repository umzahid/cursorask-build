"""Application wiring: hotkey, launcher, screenshots, model requests."""

from __future__ import annotations

import json
import logging
import os
import queue
import socket
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from . import voice as voice_io
from . import winutil
from .capture import Bitmap, Capture, CaptureError, grab_monitor, grab_window
from .config import (Config, DEFAULT_HOTKEY, DEFAULT_REGION_HOTKEY,
                     DEFAULT_VOICE_HOTKEY, VERSION, data_dir, history_path)
from .hotkey import HotkeyManager, HotkeyPoller, pretty_hotkey
from .providers import (ChatCancelled, ChatRequest, Provider, ProviderError,
                        build_system_prompt, resolve_provider, stream_answer,
                        web_target)
from .region import RegionSelector
from .settings import SettingsWindow
from .ui import Overlay, OverlayCallbacks, Toast, T

LOG = logging.getLogger("cursorask")


def configure_logging() -> None:
    if LOG.handlers:
        return
    LOG.setLevel(logging.INFO)
    try:
        path = data_dir() / "cursorask.log"
        handler: logging.Handler = RotatingFileHandler(
            path, maxBytes=512_000, backupCount=2, encoding="utf-8")
    except OSError:
        handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    LOG.addHandler(handler)
    LOG.propagate = False


# ---------------------------------------------------------------------------
# Single instance (localhost socket)
# ---------------------------------------------------------------------------

HANDSHAKE = "cursorask/1"


def _probe(port: int, timeout: float = 0.3) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(b"ping\n")
            data = sock.recv(64)
            return data.decode("utf-8", "replace").strip().startswith("cursorask")
    except OSError:
        return False


def send_command(port: int, command: str) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.6) as sock:
            sock.settimeout(0.6)
            sock.sendall(command.encode("utf-8") + b"\n")
            try:
                # Consume the handshake before closing; closing with unread
                # data can reset the connection and lose the command.
                sock.recv(64)
            except socket.timeout:
                pass
            return True
    except OSError:
        return False


def find_instance(base_port: int) -> int | None:
    for offset in range(6):
        candidate = int(base_port) + offset
        if _probe(candidate):
            return candidate
    return None


class SingleInstance:
    """Primary instance listens; later launches hand over a command and quit."""

    def __init__(self, base_port: int, on_command, handoff: str = "show"):
        self.port = int(base_port)
        self.is_primary = False
        self.error = ""
        self._on_command = on_command
        self._stop = threading.Event()
        self._server: socket.socket | None = None
        self._thread: threading.Thread | None = None

        for offset in range(6):
            candidate = int(base_port) + offset
            if _probe(candidate):
                self.port = candidate
                self.is_primary = False
                send_command(candidate, handoff)
                return

        for offset in range(6):
            candidate = int(base_port) + offset
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                server.bind(("127.0.0.1", candidate))
                server.listen(4)
                server.settimeout(0.5)
            except OSError:
                server.close()
                continue
            self._server = server
            self.port = candidate
            self.is_primary = True
            self._thread = threading.Thread(target=self._serve, name="CursorAskIPC",
                                            daemon=True)
            self._thread.start()
            return
        self.error = "CursorAsk is already running, but it did not respond."
        self.is_primary = False

    def _serve(self) -> None:
        assert self._server is not None
        while not self._stop.is_set():
            try:
                conn, _address = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(1.0)
                data = conn.recv(1024).decode("utf-8", "replace").strip()
                conn.sendall((HANDSHAKE + "\n").encode("ascii"))
                if data:
                    self._on_command(data)
            except OSError:
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def stop(self) -> None:
        self._stop.set()
        if self._server is not None:
            try:
                self._server.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=1.0)


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

class CursorAskApp:
    FALLBACK_HOTKEYS = (("ctrl+shift+a",) if winutil.IS_MAC
                        else ("ctrl+shift+space", "ctrl+alt+a"))

    def __init__(self, config_path: str | Path | None = None,
                 no_toast: bool = False, handoff: str = "show"):
        configure_logging()
        winutil.enable_dpi_awareness()
        self.config = Config.load(config_path)
        self.no_toast = no_toast
        self.config_path = self.config.path
        self.queue: "queue.Queue[tuple]" = queue.Queue()
        self.capture: Capture | None = None
        self.provider: Provider = resolve_provider(self.config)
        self.turns: list[dict[str, str]] = []
        self.chat_request: ChatRequest | None = None
        self._pending: dict[str, Any] | None = None
        self._last_answer = ""
        self._worker: threading.Thread | None = None
        self._closing = False
        self._settings: SettingsWindow | None = None
        self._active_hotkey = ""
        self._hotkey_error = ""
        self._hotkey_manager: HotkeyManager | None = None
        self._main_specs: list[str] = []
        self._active_region_hotkey = ""
        self._region_hotkey_error = ""
        self._region_specs: list[str] = []
        self._region_manager: HotkeyManager | None = None
        self._region_in_progress = False
        self._active_voice_hotkey = ""
        self._voice_hotkey_error = ""
        self._voice_specs: list[str] = []
        self._voice_manager: HotkeyManager | None = None
        self._voice_recorder: voice_io.VoiceRecorder | None = None
        self._voice_busy = False
        self._voice_opened_overlay = False
        self._voice_submit_depth = 0
        self._voice_requested_speak = False
        self._voice_generation = 0
        self._voice_error_job: str | None = None
        self._speech_generation = 0
        self._speech_player = voice_io.SpeechPlayer(
            on_error=lambda message: self.queue.put(("speech_error", message)))
        self._poller: HotkeyPoller | None = None
        self._hotkey_lock = threading.Lock()
        self._last_hotkey_at = 0.0

        self.callbacks = OverlayCallbacks(
            on_submit=self._on_submit,
            on_close=self.hide_launcher,
            on_stop=self._stop_clicked,
            on_new=self._new_conversation,
            on_region=self._begin_region_capture,
            on_capture=self._recapture,
            on_remove_capture=self._remove_capture,
            on_settings=self.open_settings,
            on_voice=self._start_voice,
            on_voice_stop=self._stop_voice,
            on_voice_cancel=self._cancel_voice,
            on_speak=self._speak_last_answer,
        )
        self.overlay = Overlay(
            self.callbacks,
            hotkey_text=pretty_hotkey(str(self.config.get("hotkey"))),
            voice_hotkey_text=pretty_hotkey(
                str(self.config.get("voice_hotkey") or DEFAULT_VOICE_HOTKEY)),
            hide_on_focus_loss=bool(self.config.get("hide_on_focus_loss")))
        self.overlay.report_callback_exception = self._tk_error

        self.instance = SingleInstance(int(self.config.get("port")),
                                       self._on_ipc_command, handoff=handoff)
        self.is_primary = self.instance.is_primary
        if not self.is_primary:
            LOG.info("Secondary instance: %s", self.instance.error or "handed over")
            self._closing = True
            try:
                self.overlay.destroy_launcher()
            except Exception:
                pass
            return

        self._register_startup_hotkeys()
        LOG.info("CursorAsk %s started on port %s (hotkey=%s)",
                 VERSION, self.instance.port, self._active_hotkey or "none")

    # -- lifecycle ---------------------------------------------------------

    def run(self, open_settings: bool = False,
            prefill: str = "", open_launcher: bool = True,
            open_voice: bool = False) -> None:
        self.overlay.after(40, self._pump)
        self.overlay.after(650, self._announce_startup)
        if open_settings:
            self.overlay.after(300, self.open_settings)
        elif prefill:
            self.overlay.after(300, lambda: self.activate(prefill=prefill))
        elif open_voice:
            self.overlay.after(300, self._start_voice)
        elif open_launcher:
            self.overlay.after(300, self.activate)
        try:
            self.overlay.mainloop()
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._cancel_chat(show_ui=False, restore_turn=False)
        if self._voice_recorder is not None:
            self._voice_recorder.cancel()
            self._voice_recorder = None
        self._stop_speech()
        if self._poller is not None:
            self._poller.stop()
            self._poller = None
        if self._hotkey_manager is not None:
            self._hotkey_manager.stop()
            self._hotkey_manager = None
        if self._region_manager is not None:
            self._region_manager.stop()
            self._region_manager = None
        if self._voice_manager is not None:
            self._voice_manager.stop()
            self._voice_manager = None
        if self.instance is not None:
            self.instance.stop()
        if self._settings is not None:
            try:
                self._settings.destroy()
            except Exception:
                pass
            self._settings = None
        try:
            self.overlay.destroy_launcher()
        except Exception:
            pass
        LOG.info("CursorAsk stopped")

    def _tk_error(self, exc_type, value, tb) -> None:
        LOG.error("Unhandled UI error", exc_info=(exc_type, value, tb))
        try:
            Toast(self.overlay, "Something went wrong", str(value)[:240],
                  accent=T.ERROR, duration=5000)
        except Exception:
            pass

    # -- hotkeys -----------------------------------------------------------

    def _register_startup_hotkeys(self) -> None:
        configured = str(self.config.get("hotkey") or DEFAULT_HOTKEY)
        specs = [configured, *self.FALLBACK_HOTKEYS]
        self._main_specs = specs
        manager = self._start_manager(specs)
        self._hotkey_manager = manager
        self._active_hotkey = manager.registered
        self._hotkey_error = manager.error
        self.overlay._hotkey_text = pretty_hotkey(self._active_hotkey)

        region_spec = str(self.config.get("region_hotkey")
                          or DEFAULT_REGION_HOTKEY)
        region_specs: list[str] = []
        if region_spec in specs:
            self._region_hotkey_error = (
                "The region shortcut must differ from the main hotkey.")
            LOG.warning("Region hotkey conflicts with the main hotkey: %s",
                        region_spec)
        else:
            region_specs = [region_spec]
            region_manager = self._start_manager(region_specs)
            self._region_manager = region_manager
            self._active_region_hotkey = region_manager.registered
            self._region_hotkey_error = region_manager.error
            if region_manager.registered:
                LOG.info("Region screenshot hotkey: %s",
                         pretty_hotkey(region_manager.registered))
            else:
                LOG.warning("Region screenshot hotkey unavailable: %s",
                            self._region_hotkey_error)
        self._region_specs = region_specs

        voice_spec = str(self.config.get("voice_hotkey")
                         or DEFAULT_VOICE_HOTKEY)
        voice_specs: list[str] = []
        if voice_spec in specs or voice_spec in region_specs:
            self._voice_hotkey_error = (
                "The voice shortcut must differ from the main and region hotkeys.")
            LOG.warning("Voice hotkey conflicts with another CursorAsk hotkey: %s",
                        voice_spec)
        else:
            voice_specs = [voice_spec]
            voice_manager = self._start_manager(voice_specs)
            self._voice_manager = voice_manager
            self._active_voice_hotkey = voice_manager.registered
            self._voice_hotkey_error = voice_manager.error
            if voice_manager.registered:
                LOG.info("Voice hotkey: %s",
                         pretty_hotkey(voice_manager.registered))
            else:
                LOG.warning("Voice hotkey unavailable: %s",
                            self._voice_hotkey_error)
        self._voice_specs = voice_specs
        self._start_poller([*specs, *region_specs, *voice_specs])

    def _start_poller(self, specs: list[str]) -> None:
        if not winutil.IS_WINDOWS:
            return
        if self._poller is not None:
            self._poller.stop()
            self._poller = None
        self._poller = HotkeyPoller(specs, self._hotkey_pressed)
        self._poller.start()
        LOG.info("Hotkey poller watching %s", ", ".join(specs))

    def _start_manager(self, specs: list[str]) -> HotkeyManager:
        manager = HotkeyManager(specs, self._hotkey_pressed)
        manager.start()
        manager.ready.wait(1.6)
        return manager

    def _hotkey_pressed(self, spec: str) -> None:
        now = time.monotonic()
        with self._hotkey_lock:
            if now - self._last_hotkey_at < 0.35:
                return
            self._last_hotkey_at = now
        if spec in self._voice_specs:
            LOG.info("Voice hotkey event: %s", spec)
            self.queue.put(("voice",))
        elif spec in self._region_specs:
            LOG.info("Region hotkey event: %s", spec)
            self.queue.put(("region",))
        else:
            LOG.info("Hotkey event: %s", spec)
            self.queue.put(("hotkey", spec))

    def _announce_startup(self) -> None:
        if self._closing:
            return
        configured = str(self.config.get("hotkey") or "")
        try:
            if self._hotkey_error and not self._active_hotkey:
                Toast(self.overlay, "Hotkey unavailable", self._hotkey_error
                      + " Change it with: python cursor_ask.py --settings",
                      accent=T.ERROR, duration=7000)
            elif self._active_hotkey and self._active_hotkey != configured:
                Toast(self.overlay, f"{pretty_hotkey(configured)} is taken",
                      f"Using {pretty_hotkey(self._active_hotkey)} instead. "
                      "You can change it in Settings.",
                      accent=T.WARN, duration=6000)
            elif (self.no_toast or not self.config.get("startup_toast")
                  or self.overlay.is_visible or self._settings is not None):
                return
            else:
                Toast(self.overlay, "CursorAsk is ready",
                      f"{pretty_hotkey(self._active_hotkey)} — ask anything about "
                      "your screen", accent=T.ACCENT, duration=2800)
        except Exception:
            LOG.debug("Could not show startup toast", exc_info=True)

    # -- event pump --------------------------------------------------------

    def _on_ipc_command(self, command: str) -> None:
        self.queue.put(("command", command))

    def _pump(self) -> None:
        if self._closing:
            return
        buffer: list[str] = []
        try:
            for _ in range(600):
                item = self.queue.get_nowait()
                kind = item[0]
                if kind == "delta":
                    if item[1] is self.chat_request:
                        buffer.append(item[2])
                    continue
                if buffer:
                    self._flush_deltas(buffer)
                self._handle_event(item)
        except queue.Empty:
            pass
        except Exception:
            LOG.exception("Error while handling events")
        if buffer:
            self._flush_deltas(buffer)
        if not self._closing:
            self.overlay.after(30, self._pump)

    def _flush_deltas(self, buffer: list[str]) -> None:
        text = "".join(buffer)
        buffer.clear()
        if text and self.overlay.is_visible and self.chat_request is not None:
            try:
                self.overlay.append_stream(text)
            except Exception:
                LOG.debug("Could not append stream text", exc_info=True)

    def _handle_event(self, item: tuple) -> None:
        kind = item[0]
        if kind != "delta":
            LOG.debug("event: %s", kind)
        if kind == "hotkey":
            if self._region_in_progress:
                return
            self.toggle_launcher()
            return
        if kind == "region":
            self._capture_region_from_hotkey()
            return
        if kind == "voice":
            self._start_voice()
            return
        if kind == "voice_level":
            if (self._voice_busy and len(item) > 2
                    and item[1] == self._voice_generation
                    and self.overlay.is_visible):
                self.overlay.set_voice_level(float(item[2]))
            return
        if kind == "voice_done":
            if len(item) > 2 and item[1] == self._voice_generation:
                self._voice_done(item[2])
            return
        if kind == "voice_error":
            if len(item) > 2 and item[1] == self._voice_generation:
                self._voice_failed(str(item[2]))
            return
        if kind == "voice_text":
            if len(item) > 2 and item[1] == self._voice_generation:
                self._voice_transcribed(str(item[2]))
            return
        if kind == "speech_error":
            LOG.warning("Speech playback error: %s", item[1])
            try:
                Toast(self.overlay, "Couldn’t play the answer", str(item[1]),
                      accent=T.WARN, duration=4200)
            except Exception:
                pass
            return
        if kind == "command":
            command = item[1]
            if command == "show":
                self.activate()
            elif command == "settings":
                self.open_settings()
            elif command.startswith("ask\t"):
                self.activate(prefill=command[4:][:2000])
            elif command == "region":
                self._capture_region_from_hotkey()
            elif command == "voice":
                self._start_voice()
            elif command == "toggle":
                self.toggle_launcher()
            elif command == "quit":
                self.shutdown()
            return
        if kind == "done":
            _, request, answer, elapsed = item
            if request is not self.chat_request:
                return
            self.chat_request = None
            pending = self._pending
            self._pending = None
            self._last_answer = answer
            if self.overlay.is_visible:
                self.overlay.finish_answer(answer, elapsed)
            self.turns.append({"role": "assistant", "text": answer})
            LOG.info("Answer received in %.1fs (%d chars)", elapsed, len(answer))
            if pending and self.config.get("save_history"):
                self._save_history(pending, answer)
            should_speak = self._voice_requested_speak
            self._voice_requested_speak = False
            if should_speak and self.config.get("voice_auto_speak"):
                self._speak_answer(answer)
            return
        if kind == "error":
            _, request, message = item
            if request is not self.chat_request:
                return
            self.chat_request = None
            pending = self._pending
            self._pending = None
            self._voice_requested_speak = False
            if pending and self.turns and self.turns[-1]["role"] == "user":
                self.turns.pop()
            LOG.warning("Provider error: %s", message)
            if self.overlay.is_visible:
                retry = (lambda: self._start_ask(pending["prompt"],
                                                 allow_image=pending["allow_image"])) \
                    if pending else None
                self.overlay.show_error(message, retry=retry)
            return
        if kind == "cancelled":
            _, request = item
            if request is self.chat_request:
                self.chat_request = None
                self._pending = None
                self._voice_requested_speak = False
                if self.overlay.is_visible:
                    self.overlay.show_stopped()
            return

    # -- launcher ----------------------------------------------------------

    def toggle_launcher(self) -> None:
        if self.overlay.is_visible:
            self.hide_launcher()
        else:
            self.activate()

    def activate(self, prefill: str = "") -> None:
        LOG.debug("activate: enter (visible=%s)", self.overlay.is_visible)
        if self._closing:
            return
        if self.overlay.is_visible:
            if prefill:
                self.overlay.set_query(prefill)
            self.overlay.focus_input()
            return
        self._cancel_chat(show_ui=False, restore_turn=False)
        self.turns = []
        self._pending = None
        self._last_answer = ""
        self.capture = None
        self.provider = resolve_provider(self.config)
        if self.config.get("auto_capture"):
            try:
                self.capture = self._capture_now()
            except CaptureError as exc:
                LOG.warning("Initial capture failed: %s", exc)
            except Exception:
                LOG.exception("Unexpected capture failure")
        self.overlay.show_launcher(self.provider, self.capture,
                                   query=prefill)
        LOG.info("Launcher opened (capture=%s)",
                 self.capture.label if self.capture else "none")

    def hide_launcher(self) -> None:
        LOG.info("hide_launcher")
        self._cancel_voice(quiet=True)
        self._stop_speech()
        self._cancel_chat(show_ui=False, restore_turn=False)
        self.overlay.hide()
        self.turns = []
        self.capture = None
        self.overlay.set_capture(None)
        self._pending = None

    def _capture_now(self) -> Capture:
        monitor = winutil.monitor_for_cursor()
        if self.config.get("capture_active_window"):
            under = winutil.window_under_cursor()
            if under:
                captured = grab_window(under[0], monitor)
                if captured is not None:
                    return captured
        return grab_monitor(monitor)

    def _remove_capture(self) -> None:
        self.capture = None
        self.overlay.set_capture(None)
        self.overlay.entry.focus_set()

    def _recapture(self) -> None:
        if self._closing:
            return
        self._cancel_chat(show_ui=False, restore_turn=False)
        self.overlay.suspend_for_capture()

        def capture_and_resume() -> None:
            try:
                captured = self._capture_now()
            except Exception as exc:
                LOG.warning("Recapture failed: %s", exc)
                self.overlay.resume_after_capture(None)
                try:
                    Toast(self.overlay, "Couldn’t take a screenshot", str(exc),
                          accent=T.ERROR)
                except Exception:
                    pass
                return
            self.capture = captured
            self.overlay.set_capture(captured)
            self.overlay.resume_after_capture(captured)

        self.overlay.after(140, capture_and_resume)

    def _begin_region_capture(self) -> None:
        self._start_region_capture(from_hotkey=False)

    def _capture_region_from_hotkey(self) -> None:
        self._start_region_capture(from_hotkey=True)

    def _start_region_capture(self, from_hotkey: bool) -> None:
        if self._closing or self._region_in_progress:
            return
        if self._voice_busy or self.overlay._voice_active:
            LOG.debug("Region capture ignored while voice is active")
            return
        if not from_hotkey and not self.overlay.is_visible:
            return
        if self._settings is not None:
            LOG.debug("Region capture ignored while settings are open")
            return

        self._region_in_progress = True
        self._cancel_chat(show_ui=False, restore_turn=False)
        was_visible = self.overlay.is_visible
        if was_visible:
            self.overlay.suspend_for_capture()
        else:
            self.overlay.withdraw()

        def fail(exc: Exception) -> None:
            self._region_in_progress = False
            LOG.warning("Region capture failed: %s", exc)
            if was_visible:
                self.overlay.resume_after_capture(None)
            try:
                Toast(self.overlay, "Couldn’t take a screenshot", str(exc),
                      accent=T.ERROR)
            except Exception:
                pass

        def show_selector() -> None:
            try:
                full = grab_monitor(winutil.monitor_for_cursor())
            except Exception as exc:
                fail(exc)
                return

            def done(bitmap: Bitmap | None) -> None:
                self._region_in_progress = False
                if bitmap is None:
                    if was_visible:
                        self.overlay.resume_after_capture(None)
                    return
                region = Capture(bitmap=bitmap, monitor=full.monitor,
                                 source="region")
                self.capture = region
                if was_visible:
                    self.overlay.set_mode("ask")
                    self.overlay.resume_after_capture(region)
                else:
                    self.turns = []
                    self._pending = None
                    self._last_answer = ""
                    self.provider = resolve_provider(self.config)
                    self.overlay.show_launcher(self.provider, region,
                                               mode="ask")
                LOG.info("Region captured: %sx%s", bitmap.width, bitmap.height)

            try:
                RegionSelector(self.overlay, full, done)
            except Exception as exc:
                LOG.exception("Could not open region selector")
                fail(exc)

        self.overlay.after(170, show_selector)

    # -- voice agent -------------------------------------------------------

    def _voice_key(self) -> str:
        provider = str(self.config.get("provider") or "auto").lower()
        own = str(self.config.get("api_key") or "").strip()
        if provider in ("openai", "auto") and own:
            return own
        return (os.environ.get("OPENAI_API_KEY", "").strip()
                or self.config.key_for("openai"))

    def _start_voice(self) -> None:
        if self._closing or self._region_in_progress:
            return
        if self._voice_busy:
            self._stop_voice()
            return
        if self.overlay._voice_active:
            self._cancel_voice(quiet=True)
        if self._voice_error_job:
            try:
                self.overlay.after_cancel(self._voice_error_job)
            except tk.TclError:
                pass
            self._voice_error_job = None
        if not self.config.get("voice_enabled"):
            Toast(self.overlay, "Voice is off",
                  "Turn on the voice agent in Settings to use the microphone.",
                  accent=T.WARN, duration=4500)
            return
        if self._settings is not None:
            return
        if not voice_io.available():
            Toast(self.overlay, "Voice audio unavailable",
                  "This build could not load the microphone libraries. "
                  "Reinstall the voice-enabled build.",
                  accent=T.ERROR, duration=6000)
            return
        key = self._voice_key()
        if not key:
            Toast(self.overlay, "Voice needs OpenAI",
                  "Add an OpenAI API key in Settings (speech-to-text and "
                  "text-to-speech use OpenAI audio).",
                  accent=T.WARN, duration=6000)
            self.overlay.after(250, self.open_settings)
            return
        provider = resolve_provider(self.config)
        self.provider = provider
        if not provider.usable:
            Toast(self.overlay, "Connect a model first",
                  "Voice can transcribe, but there is no model to answer. "
                  "Connect one in Settings.",
                  accent=T.WARN, duration=5000)
            self.activate()
            return

        self._cancel_chat(show_ui=False, restore_turn=False)
        self._stop_speech()
        self._voice_requested_speak = False
        self._voice_generation += 1
        generation = self._voice_generation
        was_visible = self.overlay.is_visible
        self._voice_opened_overlay = not was_visible
        if was_visible:
            self.overlay.begin_voice()
            self.overlay.set_voice_context(self.capture is not None)
        else:
            self.turns = []
            self._pending = None
            self._last_answer = ""
            self.capture = None
            if self.config.get("auto_capture"):
                try:
                    self.capture = self._capture_now()
                except Exception as exc:
                    LOG.warning("Voice capture failed: %s", exc)
            self.overlay.show_launcher(self.provider, self.capture,
                                       mode="ask", voice=True)
            self.overlay.set_voice_context(self.capture is not None)
        self._voice_busy = True
        self.overlay.set_voice_state("listening")
        self._voice_recorder = voice_io.VoiceRecorder(
            on_level=lambda level: self.queue.put(
                ("voice_level", generation, level)),
            on_done=lambda wav, _duration: self.queue.put(
                ("voice_done", generation, wav)),
            on_error=lambda message: self.queue.put(
                ("voice_error", generation, message)),
            max_seconds=int(self.config.get("voice_max_seconds")),
        )
        self._voice_recorder.start()
        LOG.info("Voice listening started")

    def _stop_voice(self) -> None:
        if not self._voice_busy:
            if self.overlay._voice_active:
                self._cancel_voice()
            return
        if not self._voice_recorder:
            return
        self.overlay.set_voice_state("transcribing")
        self._voice_recorder.stop()
        LOG.info("Voice recording stopped manually")

    def _cancel_voice(self, quiet: bool = False) -> None:
        self._voice_generation += 1
        self._voice_busy = False
        if self._voice_error_job:
            try:
                self.overlay.after_cancel(self._voice_error_job)
            except tk.TclError:
                pass
            self._voice_error_job = None
        if self._voice_recorder is not None:
            self._voice_recorder.cancel()
            self._voice_recorder = None
        if self.overlay._voice_active:
            self.overlay.end_voice()
        opened = self._voice_opened_overlay
        self._voice_opened_overlay = False
        if not quiet and opened:
            self.hide_launcher()

    def _voice_done(self, wav: bytes) -> None:
        if not self._voice_busy:
            return
        self._voice_recorder = None
        self.overlay.set_voice_state("transcribing")
        generation = self._voice_generation
        key = self._voice_key()
        base = str(self.config.get("voice_base_url"))
        model = str(self.config.get("voice_stt_model"))
        language = str(self.config.get("voice_language") or "")

        def worker() -> None:
            try:
                text = voice_io.transcribe(
                    wav, key, model=model, base_url=base, language=language)
            except voice_io.VoiceError as exc:
                self.queue.put(("voice_error", generation, str(exc)))
            except Exception as exc:
                LOG.exception("Voice transcription failed")
                self.queue.put(("voice_error", generation,
                                f"Speech-to-text failed. ({exc})"))
            else:
                self.queue.put(("voice_text", generation, text))

        threading.Thread(target=worker, name="CursorAskTranscribe",
                         daemon=True).start()

    def _voice_transcribed(self, text: str) -> None:
        if not self._voice_busy:
            return
        self._voice_busy = False
        self._voice_recorder = None
        self.overlay.end_voice()
        self.overlay.set_query(text)
        self._voice_requested_speak = True
        self._voice_submit_depth = 1
        try:
            self._on_submit(text, "ask")
        finally:
            self._voice_submit_depth = 0
        if self.chat_request is None:
            self._voice_requested_speak = False
        LOG.info("Voice question: %s", text)

    def _voice_failed(self, message: str) -> None:
        if not self._voice_busy:
            return
        self._voice_busy = False
        self._voice_recorder = None
        self._voice_generation += 1
        LOG.warning("Voice failed: %s", message)
        if self.overlay.is_visible and self.overlay._voice_active:
            self.overlay.set_voice_state("error", message)
            self._voice_error_job = self.overlay.after(
                2300, self._close_voice_error)
        else:
            Toast(self.overlay, "Voice unavailable", message,
                  accent=T.ERROR, duration=5500)

    def _close_voice_error(self) -> None:
        self._voice_error_job = None
        if self.overlay._voice_active:
            self.overlay.end_voice()
        opened = self._voice_opened_overlay
        self._voice_opened_overlay = False
        if opened:
            self.hide_launcher()

    def _stop_speech(self) -> None:
        self._speech_generation += 1
        self._speech_player.stop()

    def _speak_last_answer(self) -> None:
        if not self._last_answer.strip():
            Toast(self.overlay, "No answer to read yet",
                  "Ask a question first, then press Speak.",
                  accent=T.WARN, duration=3500)
            return
        self._speak_answer(self._last_answer)

    def _speak_answer(self, answer: str) -> None:
        spoken = voice_io.clean_for_speech(answer)
        if not spoken:
            return
        key = self._voice_key()
        if not key:
            Toast(self.overlay, "Voice needs OpenAI",
                  "Add an OpenAI API key in Settings to read answers aloud.",
                  accent=T.WARN, duration=5000)
            return
        base = str(self.config.get("voice_base_url"))
        model = str(self.config.get("voice_tts_model"))
        voice_name = str(self.config.get("voice_name") or "nova")
        self._stop_speech()
        generation = self._speech_generation

        def worker() -> None:
            try:
                wav = voice_io.synthesize(
                    spoken, key, model=model, voice=voice_name, base_url=base)
            except voice_io.VoiceError as exc:
                self.queue.put(("speech_error", str(exc)))
            except Exception as exc:
                LOG.exception("Speech synthesis failed")
                self.queue.put(("speech_error", f"Text-to-speech failed. ({exc})"))
            else:
                if generation == self._speech_generation:
                    self._speech_player.speak(wav)

        threading.Thread(target=worker, name="CursorAskSpeak",
                         daemon=True).start()

    # -- submitting --------------------------------------------------------

    def _on_submit(self, text: str, mode: str) -> None:
        if not self._voice_submit_depth:
            self._voice_requested_speak = False
            self._stop_speech()
        if mode == "web":
            if not text.strip():
                self.overlay.flash_entry_hint("Type a search or a URL first")
                return
            target = web_target(text, str(self.config.get("web_engine")))
            try:
                webbrowser.open(target)
            except Exception as exc:
                LOG.warning("Could not open browser: %s", exc)
                self.overlay.flash_entry_hint("Couldn’t open the browser")
                return
            LOG.info("Opened web target")
            self.hide_launcher()
            return

        provider = resolve_provider(self.config)
        self.provider = provider
        if not provider.usable:
            self.overlay.show_connect_notice(provider)
            return
        prompt = text.strip()
        if not prompt and self.capture is None:
            self.overlay.flash_entry_hint("Type a question first")
            return
        if not prompt:
            prompt = ("Explain what’s on my screen. Point out anything important, "
                      "any errors or notable details, and suggest what to do next.")
        if self.capture is not None and not provider.supports_images:
            self.overlay.show_vision_notice(
                provider,
                ask_anyway=lambda: self._start_ask(prompt, allow_image=False))
            return
        self._start_ask(prompt, allow_image=True)
    def _start_ask(self, prompt: str, allow_image: bool = True) -> None:
        if self._closing:
            return
        provider = resolve_provider(self.config)
        self.provider = provider
        if not provider.usable:
            self.overlay.show_connect_notice(provider)
            return
        self._cancel_chat(show_ui=False, restore_turn=False)

        prompt = prompt.strip() or (
            "Explain what’s on my screen and point out anything important.")
        use_image = bool(allow_image and self.capture is not None
                         and provider.images_enabled)
        self.turns.append({"role": "user", "text": prompt})
        turns_snapshot = [dict(turn) for turn in self.turns]

        image_capture = self.capture if use_image else None
        image_size = (image_capture.bitmap.width, image_capture.bitmap.height) \
            if image_capture else None
        max_dim = int(self.config.get("max_image_dim"))
        system_prompt = (build_system_prompt(self.config)
                         + f"\n\nToday is {datetime.now():%A, %d %B %Y}.")
        temperature = float(self.config.get("temperature"))
        max_tokens = int(self.config.get("max_tokens"))
        request = ChatRequest(timeout=float(self.config.get("timeout")))
        self.chat_request = request
        self._pending = {
            "prompt": prompt,
            "provider": provider,
            "allow_image": use_image,
        }
        self.overlay.begin_answer(prompt, provider)
        self.overlay.entry.configure(state="normal")

        def worker() -> None:
            started = time.perf_counter()
            image_bytes: bytes | None = None
            if image_capture is not None and provider.images_enabled:
                try:
                    bitmap = image_capture.bitmap
                    if max(bitmap.width, bitmap.height) > max_dim:
                        bitmap = bitmap.scaled(max_dim, max_dim)
                    image_bytes = bitmap.png(level=6)
                except Exception:
                    LOG.exception("Could not encode screenshot; sending text only")
                    image_bytes = None
            try:
                answer = stream_answer(
                    provider, turns_snapshot, system_prompt, image_bytes,
                    image_size, temperature, max_tokens, request,
                    lambda chunk: self.queue.put(("delta", request, chunk)))
                elapsed = time.perf_counter() - started
                self.queue.put(("done", request, answer, elapsed))
            except ChatCancelled:
                self.queue.put(("cancelled", request))
            except ProviderError as exc:
                self.queue.put(("error", request, str(exc)))
            except Exception as exc:
                LOG.exception("Unexpected model error")
                self.queue.put(("error", request,
                                f"Something went wrong: {exc}"))

        self._worker = threading.Thread(target=worker, name="CursorAskRequest",
                                        daemon=True)
        self._worker.start()
        LOG.info("Asked %s (%s)%s", provider.display, provider.kind,
                 " with screenshot" if use_image else "")

    def _stop_clicked(self) -> None:
        self._stop_speech()
        self._cancel_chat(show_ui=True, restore_turn=True)

    def _cancel_chat(self, show_ui: bool, restore_turn: bool) -> None:
        request = self.chat_request
        self.chat_request = None
        pending = self._pending
        self._pending = None
        if request is not None:
            try:
                request.cancel()
            except Exception:
                pass
        if restore_turn and pending and self.turns \
                and self.turns[-1]["role"] == "user":
            self.turns.pop()
        if show_ui and self.overlay.is_visible:
            retry = None
            if pending:
                prompt = pending["prompt"]
                allow_image = pending["allow_image"]
                retry = lambda: self._start_ask(prompt, allow_image=allow_image)
            self.overlay.show_stopped(retry)

    def _new_conversation(self) -> None:
        self._cancel_chat(show_ui=False, restore_turn=True)
        self._stop_speech()
        self._voice_requested_speak = False
        self.turns = []
        self._pending = None
        self.overlay.start_new()

    # -- settings ----------------------------------------------------------

    def open_settings(self) -> None:
        LOG.info("Opening settings")
        if self._voice_busy or self.overlay._voice_active:
            self._cancel_voice()
        if self._settings is not None:
            try:
                if self._settings.winfo_exists():
                    self._settings.lift()
                    self._settings.focus_force()
                    return
            except Exception:
                pass
            self._settings = None
        settings = SettingsWindow(
            self.overlay, self.config, self._active_hotkey,
            self._hotkey_error, on_save=self._save_settings,
            on_quit=self.shutdown, on_close=self._settings_closed)
        self._settings = settings
        self.overlay.after(120, lambda: self._register_settings_window(settings))

    def _register_settings_window(self, settings: SettingsWindow) -> None:
        try:
            if settings.winfo_exists():
                self.overlay.add_aux_window(getattr(settings, "hwnd", 0))
        except Exception:
            pass

    def _settings_closed(self) -> None:
        settings = self._settings
        if settings is not None:
            try:
                self.overlay.remove_aux_window(getattr(settings, "hwnd", 0))
            except Exception:
                pass
        self._settings = None
        if self.overlay.is_visible:
            self.overlay.entry.focus_set()

    def _save_settings(self, values: dict) -> tuple[bool, str]:
        old_data = dict(self.config.data)
        old_manager = self._hotkey_manager
        old_active = self._active_hotkey
        old_error = self._hotkey_error
        new_hotkey = str(values.get("hotkey") or "").strip().lower()
        hotkey_changed = new_hotkey and new_hotkey != str(
            self.config.get("hotkey") or "")

        if hotkey_changed:
            if old_manager is not None:
                old_manager.stop()
            new_manager = self._start_manager([new_hotkey])
            if not new_manager.registered:
                message = (new_manager.error
                           or "Could not register that shortcut.")
                new_manager.stop()
                self._hotkey_manager = self._start_manager(
                    [str(old_data.get("hotkey") or DEFAULT_HOTKEY),
                     *self.FALLBACK_HOTKEYS])
                self._active_hotkey = self._hotkey_manager.registered
                self._hotkey_error = self._hotkey_manager.error
                self.overlay._hotkey_text = pretty_hotkey(self._active_hotkey)
                return False, message
            self._hotkey_manager = new_manager
            self._active_hotkey = new_manager.registered
            self._hotkey_error = ""

        try:
            self.config.update(values)
            self.config.save()
        except OSError as exc:
            self.config.data = old_data
            if hotkey_changed:
                if self._hotkey_manager is not None:
                    self._hotkey_manager.stop()
                self._hotkey_manager = self._start_manager(
                    [str(old_data.get("hotkey") or DEFAULT_HOTKEY),
                     *self.FALLBACK_HOTKEYS])
                self._active_hotkey = self._hotkey_manager.registered
                self._hotkey_error = self._hotkey_manager.error
            else:
                self._hotkey_manager = old_manager
                self._active_hotkey = old_active
                self._hotkey_error = old_error
            return False, f"Could not save config.json: {exc}"

        self.provider = resolve_provider(self.config)
        self.overlay.set_provider(self.provider)
        self.overlay._hotkey_text = pretty_hotkey(self._active_hotkey)
        self.overlay._hide_on_focus_loss = bool(self.config.get("hide_on_focus_loss"))
        if hotkey_changed:
            self._main_specs = [new_hotkey, *self.FALLBACK_HOTKEYS]
            self._start_poller([*self._main_specs, *self._region_specs,
                                *self._voice_specs])
        LOG.info("Settings saved (provider=%s, hotkey=%s)",
                 self.provider.kind, self._active_hotkey)
        try:
            Toast(self.overlay, "Settings saved",
                  f"Model: {self.provider.display}  ·  "
                  f"Hotkey: {pretty_hotkey(self._active_hotkey)}",
                  accent=T.MINT, duration=2800)
        except Exception:
            pass
        return True, "Saved."

    # -- history -----------------------------------------------------------

    def _save_history(self, pending: dict[str, Any], answer: str) -> None:
        provider: Provider = pending["provider"]
        record = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "query": pending["prompt"],
            "answer": answer,
            "provider": provider.kind,
            "model": provider.model,
        }
        try:
            path = history_path()
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            LOG.debug("Could not write history", exc_info=True)
