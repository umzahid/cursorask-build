"""A tiny local OpenAI-compatible vision endpoint for end-to-end testing.

Run with:
    python tools/mock_model.py

It streams a canned Markdown answer and reports whether the request included
a screenshot. Use config.mock.json with provider "custom" and base_url
http://127.0.0.1:54321/v1.
"""

from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 54321

ANSWER = """\
**The VAT is showing twice because tax is calculated before the discount.**

In the order summary the discount line sits *below* the tax line, so tax is
charged on the pre-discount subtotal.

- Subtotal: **€49.00**
- Discount: **−€10.00**
- Tax charged: **€9.31** (21% of €49)
- Tax after discount: **€8.19** (21% of €39)

**Fix:** apply the discount to the line total before computing tax, or move
the discount row above the tax row in the summary template.

```python
tax = round((subtotal - discount) * 0.21, 2)
```

{image_note}
"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        if self.path.startswith("/v1/models"):
            payload = json.dumps({"data": [{"id": "mock-vision"}],
                                  "object": "list"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            body = {}
        content = body.get("messages", [{}])[-1].get("content", "")
        has_image = isinstance(content, list) and any(
            isinstance(part, dict) and part.get("type") == "image_url"
            for part in content)
        image_note = ("Screenshot received: 1920×1080 (PNG)." if has_image
                      else "No screenshot was attached.")
        answer = ANSWER.format(image_note=image_note)
        print(f"[mock] request path={self.path} image={has_image} "
              f"model={body.get('model')}", flush=True)

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        words = answer.split(" ")
        for index, word in enumerate(words):
            chunk = {"choices": [{"delta": {"content": word + (" " if index < len(words) - 1 else "")}}]}
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            self.wfile.flush()
            time.sleep(0.006)
        self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n')
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.daemon_threads = True
    print(f"mock model listening on http://127.0.0.1:{PORT}/v1", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
