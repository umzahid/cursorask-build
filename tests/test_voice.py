"""Tests for voice helpers and the OpenAI audio HTTP calls (no microphone)."""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cursorask.voice import (VoiceError, clean_for_speech, synthesize,
                             transcribe)


class _AudioHandler(BaseHTTPRequestHandler):
    records: list[dict] = []
    unauthorized = False

    def log_message(self, *_args) -> None:
        pass

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        self.__class__.records.append({
            "path": self.path,
            "auth": self.headers.get("Authorization", ""),
            "content_type": self.headers.get("Content-Type", ""),
            "body": body,
        })
        if self.__class__.unauthorized:
            payload = b'{"error":{"message":"invalid credentials"}}'
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path.endswith("/audio/transcriptions"):
            payload = b'{"text":"What is wrong with this invoice?"}'
            content_type = "application/json"
        else:
            payload = b"RIFF" + b"\x00" * 64
            content_type = "audio/wav"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class VoiceHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        _AudioHandler.records = []
        _AudioHandler.unauthorized = False
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _AudioHandler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def test_transcribe_multipart(self) -> None:
        text = transcribe(b"WAVDATA", "sk-test", model="gpt-4o-mini-transcribe",
                         base_url=self.base, language="en")
        self.assertEqual(text, "What is wrong with this invoice?")
        record = _AudioHandler.records[-1]
        self.assertEqual(record["path"], "/v1/audio/transcriptions")
        self.assertEqual(record["auth"], "Bearer sk-test")
        self.assertIn("multipart/form-data", record["content_type"])
        self.assertIn(b'name="model"', record["body"])
        self.assertIn(b"gpt-4o-mini-transcribe", record["body"])
        self.assertIn(b'filename="audio.wav"', record["body"])
        self.assertIn(b"WAVDATA", record["body"])
        self.assertIn(b'name="language"', record["body"])

    def test_transcribe_rejects_bad_key(self) -> None:
        _AudioHandler.unauthorized = True
        with self.assertRaises(VoiceError) as caught:
            transcribe(b"WAVDATA", "bad-key", model="whisper-1",
                       base_url=self.base)
        message = str(caught.exception)
        self.assertIn("API key", message)
        self.assertIn("invalid credentials", message)

    def test_synthesize(self) -> None:
        wav = synthesize("Hello there", "sk-test", model="gpt-4o-mini-tts",
                        voice="nova", base_url=self.base)
        self.assertTrue(wav.startswith(b"RIFF"))
        record = _AudioHandler.records[-1]
        self.assertEqual(record["path"], "/v1/audio/speech")
        payload = json.loads(record["body"].decode())
        self.assertEqual(payload["model"], "gpt-4o-mini-tts")
        self.assertEqual(payload["voice"], "nova")
        self.assertEqual(payload["response_format"], "wav")


class SpeechCleaningTests(unittest.TestCase):
    def test_removes_markdown_and_code(self) -> None:
        markdown = (
            "## Result\n\n**The total is €49.**\n\n"
            "```python\nprint('not read')\n```\n"
            "See [the docs](https://example.com) and `VAT`.\n\n"
            "- First item\n- Second item"
        )
        spoken = clean_for_speech(markdown)
        self.assertIn("The total is €49.", spoken)
        self.assertIn("the docs", spoken)
        self.assertIn("VAT", spoken)
        self.assertNotIn("```", spoken)
        self.assertNotIn("https://", spoken)
        self.assertNotIn("not read", spoken)
        self.assertNotIn("##", spoken)
        self.assertNotIn("- First", spoken)

    def test_limits_length(self) -> None:
        spoken = clean_for_speech("word " * 500)
        self.assertLessEqual(len(spoken), 601)


if __name__ == "__main__":
    unittest.main()
