"""Provider payload and streaming tests against a local mock HTTP server."""

from __future__ import annotations

import base64
import json
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cursorask.providers import (ChatCancelled, ChatRequest, Provider,
                                 ProviderError, build_gemini_payload,
                                 build_ollama_payload, build_openai_payload,
                                 resolve_provider, stream_answer, web_target)
from cursorask.config import Config


class _QuietHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args) -> None:  # silence test output
        pass


class _StreamHandler(_QuietHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        self.server.records.append({
            "path": self.path,
            "headers": dict(self.headers),
            "body": body,
        })
        if self.path.endswith("/chat/completions"):
            self._sse([
                {"choices": [{"delta": {"content": "Hel"}}]},
                {"choices": [{"delta": {"content": "lo"}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ])
        elif "streamGenerateContent" in self.path:
            self._sse([
                {"candidates": [{"content": {"parts": [{"text": "Gem"}]}}]},
                {"candidates": [{"content": {"parts": [{"text": "ini"}]},
                                 "finishReason": "STOP"}]},
            ])
        elif self.path.endswith("/api/chat"):
            lines = [
                {"message": {"role": "assistant", "content": "Ol"}, "done": False},
                {"message": {"role": "assistant", "content": "lama"}, "done": False},
                {"message": {"role": "assistant", "content": ""}, "done": True},
            ]
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            for line in lines:
                self.wfile.write((json.dumps(line) + "\n").encode())
                self.wfile.flush()
        else:
            self.send_error(404)

    def _sse(self, events: list[dict]) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event in events:
            self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class _UnauthorizedHandler(_QuietHandler):
    def do_POST(self) -> None:
        body = b'{"error":{"message":"invalid credentials"}}'
        self.send_response(401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class MockServer:
    def __init__(self, handler=_StreamHandler):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.httpd.daemon_threads = True
        self.httpd.records = []
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def port(self) -> int:
        return self.httpd.server_address[1]

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def make_provider(kind: str, port: int, **overrides) -> Provider:
    bases = {
        "openai": f"http://127.0.0.1:{port}/v1",
        "deepseek": f"http://127.0.0.1:{port}",
        "custom": f"http://127.0.0.1:{port}/v1",
        "gemini": f"http://127.0.0.1:{port}/v1beta",
        "ollama": f"http://127.0.0.1:{port}",
    }
    names = {"openai": "OpenAI", "deepseek": "DeepSeek", "custom": "Custom",
             "gemini": "Google Gemini", "ollama": "Ollama (local)"}
    models = {"openai": "mock", "deepseek": "mock", "custom": "mock",
              "gemini": "gemini-test", "ollama": "mock"}
    values = dict(kind=kind, name=names[kind], model=models[kind],
                  base_url=bases[kind], api_key="test-key",
                  supports_images=kind != "deepseek",
                  requires_key=kind in ("openai", "deepseek", "gemini"))
    values.update(overrides)
    return Provider(**values)


class PayloadTests(unittest.TestCase):
    def test_openai_image_attachment(self) -> None:
        provider = make_provider("openai", 1)
        payload = build_openai_payload(
            provider, [{"role": "user", "text": "Explain this"}], "sys",
            b"PNGDATA", (800, 600), 0.2, 256)
        content = payload["messages"][-1]["content"]
        self.assertIsInstance(content, list)
        self.assertEqual(content[0]["type"], "text")
        self.assertIn("800×600", content[0]["text"])
        self.assertTrue(content[1]["image_url"]["url"].startswith(
            "data:image/png;base64,"))
        self.assertEqual(base64.b64decode(
            content[1]["image_url"]["url"].split(",", 1)[1]), b"PNGDATA")
        self.assertEqual(payload["max_tokens"], 256)

    def test_text_only_provider_drops_image(self) -> None:
        provider = make_provider("deepseek", 1)
        payload = build_openai_payload(
            provider, [{"role": "user", "text": "Explain this"}], "sys",
            b"PNGDATA", (800, 600), 0.2, 256)
        content = payload["messages"][-1]["content"]
        self.assertIsInstance(content, str)
        self.assertNotIn("base64", content)

    def test_disabled_sending_drops_image(self) -> None:
        provider = make_provider("openai", 1, send_images=False)
        self.assertTrue(provider.supports_images)
        self.assertFalse(provider.images_enabled)
        payload = build_openai_payload(
            provider, [{"role": "user", "text": "Explain this"}], "sys",
            b"PNGDATA", (800, 600), 0.2, 256)
        content = payload["messages"][-1]["content"]
        self.assertIsInstance(content, str)
        self.assertNotIn("base64", content)

    def test_gemini_payload(self) -> None:
        provider = make_provider("gemini", 1)
        payload = build_gemini_payload(
            provider, [{"role": "user", "text": "Hi"}], "system",
            b"PNGDATA", (10, 20), 0.1, 100)
        parts = payload["contents"][-1]["parts"]
        self.assertEqual(parts[-1]["inline_data"]["mime_type"], "image/png")
        self.assertEqual(payload["system_instruction"]["parts"][0]["text"], "system")
        self.assertEqual(payload["generationConfig"]["maxOutputTokens"], 100)

    def test_ollama_payload(self) -> None:
        provider = make_provider("ollama", 1)
        payload = build_ollama_payload(
            provider, [{"role": "user", "text": "Hi"}], "sys",
            b"PNGDATA", None, 0.3, 200)
        message = payload["messages"][-1]
        self.assertEqual(base64.b64decode(message["images"][0]), b"PNGDATA")
        self.assertEqual(payload["options"]["num_predict"], 200)


class StreamingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = MockServer()

    def tearDown(self) -> None:
        self.server.stop()

    def _run(self, provider: Provider, image: bytes | None = b"PNGDATA"):
        deltas: list[str] = []
        request = ChatRequest(timeout=5)
        answer = stream_answer(
            provider, [{"role": "user", "text": "What is this?"}], "sys",
            image, (1920, 1080), 0.2, 128, request, deltas.append)
        return answer, deltas, request

    def test_openai_streaming(self) -> None:
        provider = make_provider("openai", self.server.port)
        answer, deltas, _ = self._run(provider)
        self.assertEqual(answer, "Hello")
        self.assertEqual("".join(deltas), "Hello")
        record = self.server.httpd.records[0]
        self.assertEqual(record["path"], "/v1/chat/completions")
        self.assertEqual(record["headers"].get("Authorization"), "Bearer test-key")
        self.assertEqual(record["body"]["stream"], True)
        self.assertEqual(record["body"]["messages"][0]["role"], "system")
        content = record["body"]["messages"][-1]["content"]
        self.assertIn("base64", json.dumps(content))

    def test_gemini_streaming(self) -> None:
        provider = make_provider("gemini", self.server.port)
        answer, deltas, _ = self._run(provider)
        self.assertEqual(answer, "Gemini")
        record = self.server.httpd.records[0]
        parsed = urllib.parse.urlsplit(record["path"])
        self.assertTrue(parsed.path.startswith(
            "/v1beta/models/gemini-test:streamGenerateContent"))
        query = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(query["key"], ["test-key"])
        self.assertEqual(query["alt"], ["sse"])
        parts = record["body"]["contents"][-1]["parts"]
        self.assertTrue(any("inline_data" in part for part in parts))

    def test_ollama_streaming(self) -> None:
        provider = make_provider("ollama", self.server.port)
        answer, deltas, _ = self._run(provider)
        self.assertEqual(answer, "Ollama")
        record = self.server.httpd.records[0]
        self.assertEqual(record["path"], "/api/chat")
        self.assertEqual(record["body"]["messages"][-1]["images"][0],
                         base64.b64encode(b"PNGDATA").decode())

    def test_deepseek_drops_image(self) -> None:
        provider = make_provider("deepseek", self.server.port)
        answer, _, _ = self._run(provider)
        self.assertEqual(answer, "Hello")
        record = self.server.httpd.records[0]
        self.assertIsInstance(record["body"]["messages"][-1]["content"], str)

    def test_unauthorized_error(self) -> None:
        server = MockServer(_UnauthorizedHandler)
        self.addCleanup(server.stop)
        provider = make_provider("openai", server.port)
        with self.assertRaises(ProviderError) as caught:
            self._run(provider)
        message = str(caught.exception)
        self.assertIn("API key", message)
        self.assertIn("invalid credentials", message)

    def test_cancel_mid_stream(self) -> None:
        provider = make_provider("openai", self.server.port)
        request = ChatRequest(timeout=5)
        seen: list[str] = []

        def on_delta(text: str) -> None:
            seen.append(text)
            request.cancel()

        with self.assertRaises(ChatCancelled):
            stream_answer(provider, [{"role": "user", "text": "x"}], "sys",
                          None, None, 0.2, 10, request, on_delta)
        self.assertEqual(seen, ["Hel"])


class ResolutionTests(unittest.TestCase):
    def test_explicit_provider(self) -> None:
        cfg = Config({"provider": "openai", "api_key": "sk-local"}, None)
        provider = resolve_provider(cfg)
        self.assertEqual(provider.kind, "openai")
        self.assertTrue(provider.usable)
        self.assertEqual(provider.model, "gpt-4o-mini")

    def test_missing_key(self) -> None:
        cfg = Config({"provider": "gemini"}, None)
        provider = resolve_provider(cfg)
        self.assertFalse(provider.usable)
        self.assertIn("API key", provider.issue)

    def test_custom_requires_endpoint(self) -> None:
        cfg = Config({"provider": "custom"}, None)
        provider = resolve_provider(cfg)
        self.assertFalse(provider.usable)
        self.assertIn("endpoint", provider.issue.lower())
        cfg.update({"base_url": "http://127.0.0.1:1234/v1", "model": "local"})
        self.assertTrue(resolve_provider(cfg).usable)

    def test_screenshot_sending_can_be_disabled(self) -> None:
        cfg = Config({"provider": "openai", "api_key": "sk-test",
                      "send_screenshots": False}, None)
        provider = resolve_provider(cfg)
        self.assertTrue(provider.usable)
        self.assertTrue(provider.supports_images)
        self.assertFalse(provider.send_images)
        self.assertFalse(provider.images_enabled)

    def test_web_target(self) -> None:
        engine = "https://duckduckgo.com/?q={query}"
        self.assertEqual(web_target("hello world", engine),
                         "https://duckduckgo.com/?q=hello+world")
        self.assertEqual(web_target("https://example.com/a?b=1", engine),
                         "https://example.com/a?b=1")
        self.assertEqual(web_target("example.com", engine), "https://example.com")
        self.assertEqual(web_target("www.example.com/x", engine),
                         "https://www.example.com/x")
        self.assertEqual(web_target("1.5 + 2", engine),
                         "https://duckduckgo.com/?q=1.5+%2B+2")


if __name__ == "__main__":
    unittest.main()
