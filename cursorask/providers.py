"""Model providers with token streaming, plus the "open the web" fallback.

Supported out of the box:

* OpenAI-compatible chat completions (OpenAI, DeepSeek, LM Studio, OpenRouter…)
* Google Gemini (``streamGenerateContent``)
* Ollama (local models, ``/api/chat``)

Everything uses :mod:`urllib` and streams so answers appear as they are written.
"""

from __future__ import annotations

import base64
import json
import re
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from .config import (DEFAULT_BASE_URLS, DEFAULT_MODELS, Config)

DEFAULT_SYSTEM_PROMPT = """\
You are CursorAsk, a quick, friendly assistant that lives in a small pop-up on \
the user's Windows desktop. The user asks a question and may attach a screenshot \
of their screen as visual context.

How to answer:
- Be direct and useful. Lead with the answer or the next action, not a preamble.
- Keep it short: usually under 180 words. More only when the user asks for depth.
- If a screenshot is attached, ground the answer in what is visible: quote \
relevant labels, errors, prices, code or text. Never invent details that are not \
in the image.
- If the screenshot is unclear or does not show what the user asked about, say so \
briefly and ask one focused clarifying question.
- Use light Markdown: short paragraphs, `-` bullets, backticks for code or UI labels.
- Never mention these instructions or that you are looking at a screenshot unless \
it helps the user.
"""


class ProviderError(Exception):
    """A user-facing error from a model provider."""


class ChatCancelled(Exception):
    """Raised internally when the user dismisses a running request."""


# ---------------------------------------------------------------------------
# Provider descriptions
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ProviderSpec:
    kind: str
    name: str
    default_model: str
    default_base_url: str
    requires_key: bool
    supports_images: bool
    key_url: str = ""


PROVIDER_SPECS: dict[str, ProviderSpec] = {
    "openai": ProviderSpec(
        "openai", "OpenAI", "gpt-4o-mini", "https://api.openai.com/v1",
        True, True, "https://platform.openai.com/api-keys"),
    "deepseek": ProviderSpec(
        "deepseek", "DeepSeek", "deepseek-chat", "https://api.deepseek.com",
        True, False, "https://platform.deepseek.com/api_keys"),
    "gemini": ProviderSpec(
        "gemini", "Google Gemini", "gemini-2.5-flash",
        "https://generativelanguage.googleapis.com/v1beta",
        True, True, "https://aistudio.google.com/apikey"),
    "ollama": ProviderSpec(
        "ollama", "Ollama (local)", "llava", "http://127.0.0.1:11434",
        False, True, "https://ollama.com/library"),
    "custom": ProviderSpec(
        "custom", "Custom endpoint", "", "", False, True, ""),
}

PROVIDER_LABELS: dict[str, str] = {
    "auto": "Auto-detect",
    **{kind: spec.name for kind, spec in PROVIDER_SPECS.items()},
}
LABEL_TO_PROVIDER: dict[str, str] = {v: k for k, v in PROVIDER_LABELS.items()}


@dataclass(frozen=True)
class Provider:
    kind: str
    name: str
    model: str
    base_url: str
    api_key: str
    supports_images: bool
    requires_key: bool
    issue: str = ""
    key_url: str = ""
    send_images: bool = True

    @property
    def usable(self) -> bool:
        return not self.issue

    @property
    def display(self) -> str:
        if not self.kind:
            return "Not connected"
        return f"{self.model} · {self.name}" if self.model else self.name

    @property
    def images_enabled(self) -> bool:
        return bool(self.supports_images and self.send_images and self.usable)


def resolve_provider(cfg: Config) -> Provider:
    configured = str(cfg.get("provider") or "auto")
    kind = configured if configured != "auto" else cfg.hinted_provider()
    if not kind or kind not in PROVIDER_SPECS:
        return Provider(
            kind="", name="Not connected", model="", base_url="", api_key="",
            supports_images=False, requires_key=True,
            issue="Connect a model in Settings to ask questions.",
        )

    spec = PROVIDER_SPECS[kind]
    api_key = cfg.key_for(kind)
    model = str(cfg.get("model") or spec.default_model).strip()
    base_url = str(cfg.get("base_url") or spec.default_base_url).strip().rstrip("/")
    supports_images = bool(spec.supports_images)
    send_images = bool(cfg.get("send_screenshots"))

    issue = ""
    if spec.requires_key and not api_key:
        issue = f"Add your {spec.name} API key in Settings."
    elif kind == "custom" and not base_url:
        issue = "Add an API endpoint in Settings."
    elif not model:
        issue = "Choose a model name in Settings."

    return Provider(
        kind=kind, name=spec.name, model=model, base_url=base_url,
        api_key=api_key, supports_images=supports_images,
        requires_key=spec.requires_key, issue=issue, key_url=spec.key_url,
        send_images=send_images,
    )


def default_model_for(kind: str) -> str:
    return DEFAULT_MODELS.get(kind, "")


def default_base_for(kind: str) -> str:
    return DEFAULT_BASE_URLS.get(kind, "")


# ---------------------------------------------------------------------------
# Streaming request plumbing
# ---------------------------------------------------------------------------

@dataclass
class ChatRequest:
    """Cancellation handle shared with the UI thread."""

    timeout: float = 120.0
    cancel_event: threading.Event = field(default_factory=threading.Event)
    _response: Any = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def attach(self, response: Any) -> None:
        with self._lock:
            self._response = response
        if self.cancelled:
            self.close()

    def close(self) -> None:
        with self._lock:
            response, self._response = self._response, None
        if response is not None:
            try:
                response.close()
            except Exception:
                pass

    def cancel(self) -> None:
        self.cancel_event.set()
        self.close()

    def check(self) -> None:
        if self.cancelled:
            raise ChatCancelled()


def _iter_lines(response: Any, request: ChatRequest) -> Iterable[str]:
    try:
        for raw in response:
            request.check()
            yield raw.decode("utf-8", "replace")
    except ChatCancelled:
        raise
    except (OSError, ValueError, AttributeError) as exc:
        if request.cancelled:
            raise ChatCancelled() from exc
        raise ProviderError("The connection to the model was interrupted.") from exc


def _iter_sse_data(response: Any, request: ChatRequest) -> Iterable[str]:
    for line in _iter_lines(response, request):
        line = line.strip()
        if not line or line.startswith(":") or not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data:
            continue
        if data == "[DONE]":
            return
        yield data


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str],
               request: ChatRequest, stream: bool = True) -> Any:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    merged = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
        "User-Agent": "CursorAsk/1.0",
        **headers,
    }
    req = urllib.request.Request(url, data=body, headers=merged, method="POST")
    try:
        response = urllib.request.urlopen(req, timeout=request.timeout)
    except urllib.error.HTTPError as exc:
        detail = _read_error_body(exc)
        raise ProviderError(_friendly_http_error(exc.code, detail)) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, (TimeoutError, socket.timeout)):
            raise ProviderError("The model took too long to respond.") from exc
        raise ProviderError(
            "Can't reach the model service. Check your internet connection "
            f"or the endpoint URL. ({reason})") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise ProviderError("The model took too long to respond.") from exc
    except ValueError as exc:
        raise ProviderError(f"The endpoint URL looks invalid: {exc}") from exc
    request.attach(response)
    return response


def _read_error_body(error: urllib.error.HTTPError) -> str:
    try:
        raw = error.read(8192)
    except Exception:
        return ""
    text = raw.decode("utf-8", "replace").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return text[:400]
    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, dict):
        return str(err.get("message") or err)[:400]
    if isinstance(err, str):
        return err[:400]
    if isinstance(data, dict):
        for key in ("message", "detail"):
            if data.get(key):
                return str(data[key])[:400]
    return text[:400]


def _friendly_http_error(status: int, detail: str) -> str:
    if status in (401, 403):
        message = "The API key was rejected. Check it in Settings."
    elif status == 404:
        message = ("The model or endpoint was not found. Check the model name "
                   "and endpoint in Settings.")
    elif status == 413:
        message = "The screenshot was too large for this model. Try a smaller region."
    elif status == 429:
        message = "The provider is rate-limiting requests. Wait a moment and try again."
    elif 500 <= status < 600:
        message = f"The model service had an error (HTTP {status}). Try again in a moment."
    elif status == 400:
        message = "The provider rejected the request."
    else:
        message = f"The model request failed (HTTP {status})."
    if detail:
        message = f"{message}\n\n{detail}"
    return message


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _image_note(width: int, height: int) -> str:
    return (f"[Screenshot attached: {width}×{height} px captured from the "
            f"user's screen. Use it as visual context.]")


def build_system_prompt(cfg: Config) -> str:
    custom = str(cfg.get("system_prompt") or "").strip()
    return custom or DEFAULT_SYSTEM_PROMPT


# ---------------------------------------------------------------------------
# Payload builders (kept pure so they are easy to test)
# ---------------------------------------------------------------------------

def build_openai_payload(provider: Provider, turns: list[dict[str, str]],
                         system_prompt: str, image: bytes | None,
                         image_size: tuple[int, int] | None,
                         temperature: float, max_tokens: int) -> dict[str, Any]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    last_user_index = max((i for i, t in enumerate(turns) if t["role"] == "user"),
                          default=-1)
    for index, turn in enumerate(turns):
        role = "assistant" if turn["role"] == "assistant" else "user"
        text = turn.get("text", "")
        attach = (image is not None and provider.images_enabled
                  and role == "user" and index == last_user_index)
        if attach and image_size:
            text = f"{_image_note(*image_size)}\n\n{text}".strip()
        if attach:
            messages.append({
                "role": "user",
                "content": [
                    {"type": "text", "text": text or "What is in this screenshot?"},
                    {"type": "image_url", "image_url": {
                        "url": f"data:image/png;base64,{_b64(image)}",
                        "detail": "high",
                    }},
                ],
            })
        else:
            messages.append({"role": role, "content": text})
    return {
        "model": provider.model,
        "messages": messages,
        "stream": True,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }


def build_gemini_payload(provider: Provider, turns: list[dict[str, str]],
                         system_prompt: str, image: bytes | None,
                         image_size: tuple[int, int] | None,
                         temperature: float, max_tokens: int) -> dict[str, Any]:
    contents: list[dict[str, Any]] = []
    last_user_index = max((i for i, t in enumerate(turns) if t["role"] == "user"),
                          default=-1)
    for index, turn in enumerate(turns):
        role = "model" if turn["role"] == "assistant" else "user"
        text = turn.get("text", "")
        parts: list[dict[str, Any]] = []
        attach = (image is not None and provider.images_enabled
                  and role == "user" and index == last_user_index)
        if attach and image_size:
            text = f"{_image_note(*image_size)}\n\n{text}".strip()
        if text:
            parts.append({"text": text})
        if attach:
            parts.append({"inline_data": {
                "mime_type": "image/png",
                "data": _b64(image),
            }})
        if not parts:
            parts.append({"text": "What is in this screenshot?"})
        contents.append({"role": role, "parts": parts})
    return {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        },
    }


def build_ollama_payload(provider: Provider, turns: list[dict[str, str]],
                         system_prompt: str, image: bytes | None,
                         image_size: tuple[int, int] | None,
                         temperature: float, max_tokens: int) -> dict[str, Any]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    last_user_index = max((i for i, t in enumerate(turns) if t["role"] == "user"),
                          default=-1)
    for index, turn in enumerate(turns):
        role = "assistant" if turn["role"] == "assistant" else "user"
        text = turn.get("text", "")
        attach = (image is not None and provider.images_enabled
                  and role == "user" and index == last_user_index)
        message: dict[str, Any] = {"role": role, "content": text}
        if attach:
            if image_size:
                message["content"] = f"{_image_note(*image_size)}\n\n{text}".strip()
            message["images"] = [_b64(image)]
        messages.append(message)
    return {
        "model": provider.model,
        "messages": messages,
        "stream": True,
        "options": {"temperature": temperature, "num_predict": max_tokens},
    }


# ---------------------------------------------------------------------------
# Transport + streaming
# ---------------------------------------------------------------------------

def _openai_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def _gemini_url(base_url: str, model: str) -> str:
    base = base_url.rstrip("/")
    if not base.endswith("/models"):
        base = f"{base}/models"
    return f"{base}/{urllib.parse.quote(model)}:streamGenerateContent"


def _ollama_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/api/chat"):
        return base
    return f"{base}/api/chat"


def stream_answer(provider: Provider, turns: list[dict[str, str]],
                  system_prompt: str, image: bytes | None,
                  image_size: tuple[int, int] | None, temperature: float,
                  max_tokens: int, request: ChatRequest,
                  on_delta: Callable[[str], None]) -> str:
    """Stream a completion, calling ``on_delta`` with text pieces."""
    if not provider.usable:
        raise ProviderError(provider.issue)
    if not provider.images_enabled:
        image = None

    if provider.kind in ("openai", "deepseek", "custom"):
        return _stream_openai(provider, turns, system_prompt, image, image_size,
                              temperature, max_tokens, request, on_delta)
    if provider.kind == "gemini":
        return _stream_gemini(provider, turns, system_prompt, image, image_size,
                              temperature, max_tokens, request, on_delta)
    if provider.kind == "ollama":
        return _stream_ollama(provider, turns, system_prompt, image, image_size,
                              temperature, max_tokens, request, on_delta)
    raise ProviderError("This provider is not supported yet.")


def _stream_openai(provider: Provider, turns, system_prompt, image, image_size,
                   temperature, max_tokens, request, on_delta) -> str:
    payload = build_openai_payload(provider, turns, system_prompt, image,
                                   image_size, temperature, max_tokens)
    headers: dict[str, str] = {}
    if provider.api_key:
        headers["Authorization"] = f"Bearer {provider.api_key}"
    response = _post_json(_openai_url(provider.base_url), payload, headers, request)

    pieces: list[str] = []
    finish_reason = ""
    for data in _iter_sse_data(response, request):
        try:
            event = json.loads(data)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("error"):
            raise ProviderError(_event_error(event))
        choices = event.get("choices") if isinstance(event, dict) else None
        if not choices:
            continue
        choice = choices[0] or {}
        delta = choice.get("delta") or {}
        content = delta.get("content")
        if isinstance(content, list):  # some gateways return content parts
            content = "".join(
                str(part.get("text", "")) for part in content
                if isinstance(part, dict))
        if isinstance(content, str) and content:
            pieces.append(content)
            on_delta(content)
        finish_reason = choice.get("finish_reason") or finish_reason

    request.check()
    if not pieces:
        if finish_reason == "content_filter":
            raise ProviderError("The provider filtered this response. Try rephrasing.")
        raise ProviderError("The model returned an empty response. Try again.")
    return "".join(pieces)


def _stream_gemini(provider: Provider, turns, system_prompt, image, image_size,
                   temperature, max_tokens, request, on_delta) -> str:
    payload = build_gemini_payload(provider, turns, system_prompt, image,
                                   image_size, temperature, max_tokens)
    url = (_gemini_url(provider.base_url, provider.model)
           + "?alt=sse&key=" + urllib.parse.quote(provider.api_key, safe=""))
    response = _post_json(url, payload, {}, request)

    pieces: list[str] = []
    block_reason = ""
    finish_reason = ""
    for data in _iter_sse_data(response, request):
        try:
            event = json.loads(data)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("error"):
            raise ProviderError(_event_error(event))
        feedback = (event.get("promptFeedback") or {}) if isinstance(event, dict) else {}
        block_reason = feedback.get("blockReason") or block_reason
        for candidate in (event.get("candidates") or []):
            finish_reason = candidate.get("finishReason") or finish_reason
            content = candidate.get("content") or {}
            for part in (content.get("parts") or []):
                if not isinstance(part, dict) or part.get("thought"):
                    continue
                text = part.get("text")
                if isinstance(text, str) and text:
                    pieces.append(text)
                    on_delta(text)

    request.check()
    if not pieces:
        if block_reason:
            raise ProviderError(
                f"Gemini blocked the request ({block_reason}). Try another screenshot "
                "or rephrase the question.")
        if finish_reason == "SAFETY":
            raise ProviderError("Gemini stopped the response for safety reasons.")
        raise ProviderError("The model returned an empty response. Try again.")
    return "".join(pieces)


def _stream_ollama(provider: Provider, turns, system_prompt, image, image_size,
                   temperature, max_tokens, request, on_delta) -> str:
    payload = build_ollama_payload(provider, turns, system_prompt, image,
                                   image_size, temperature, max_tokens)
    response = _post_json(_ollama_url(provider.base_url), payload, {}, request)

    pieces: list[str] = []
    for line in _iter_lines(response, request):
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("error"):
            raise ProviderError(str(event["error"]))
        message = (event.get("message") or {}) if isinstance(event, dict) else {}
        content = message.get("content")
        if isinstance(content, str) and content:
            pieces.append(content)
            on_delta(content)
        if event.get("done"):
            break
    request.check()
    if not pieces:
        raise ProviderError(
            "Ollama returned an empty response. Make sure the model is pulled "
            f"(ollama pull {provider.model}).")
    return "".join(pieces)


def _event_error(event: dict[str, Any]) -> str:
    error = event.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or error)
    return str(error)


# ---------------------------------------------------------------------------
# Connectivity check used by the Settings dialog
# ---------------------------------------------------------------------------

def test_connection(provider: Provider) -> str:
    if not provider.usable:
        raise ProviderError(provider.issue)
    request = ChatRequest(timeout=12)
    headers = {"User-Agent": "CursorAsk/1.0"}
    if provider.api_key:
        headers["Authorization"] = f"Bearer {provider.api_key}"
    if provider.kind == "ollama":
        url = provider.base_url.rstrip("/") + "/api/tags"
    elif provider.kind == "gemini":
        url = (provider.base_url.rstrip("/")
               + "/models?key=" + urllib.parse.quote(provider.api_key, safe=""))
    else:
        url = provider.base_url.rstrip("/") + "/models"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            raw = response.read(2_000_000)
    except urllib.error.HTTPError as exc:
        detail = _read_error_body(exc)
        if provider.kind == "custom" and exc.code == 404:
            return "Endpoint reachable. The /models route is not available here."
        raise ProviderError(_friendly_http_error(exc.code, detail)) from exc
    except urllib.error.URLError as exc:
        raise ProviderError(f"Can't reach the endpoint. ({getattr(exc, 'reason', exc)})") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise ProviderError("The endpoint timed out.") from exc

    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except json.JSONDecodeError:
        return "Endpoint reachable."
    if provider.kind == "ollama":
        names = [str(item.get("name", "")) for item in data.get("models", [])]
        if provider.model and not any(
                name == provider.model or name.startswith(provider.model + ":")
                for name in names):
            return (f"Ollama is running, but “{provider.model}” is not installed. "
                    f"Run: ollama pull {provider.model}")
        return f"Ollama is ready ({len(names)} model{'s' if len(names) != 1 else ''})."
    if provider.kind == "gemini":
        count = len(data.get("models", [])) if isinstance(data, dict) else 0
        return f"Key works ({count} Gemini models available)."
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        count = len(data["data"])
        return f"Key works ({count} models available)."
    return "Connection works."


# ---------------------------------------------------------------------------
# Web search / URL handling
# ---------------------------------------------------------------------------

_DOMAIN_RE = re.compile(
    r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}(?::\d{1,5})?(?:/\S*)?$",
    re.IGNORECASE,
)


def web_target(query: str, engine: str) -> str:
    """Turn a query into a browser URL, passing through URLs and domains."""
    text = query.strip()
    if re.match(r"^https?://\S+$", text, re.IGNORECASE):
        return text
    if re.match(r"^www\.\S+$", text, re.IGNORECASE):
        return "https://" + text
    if " " not in text and _DOMAIN_RE.match(text):
        return "https://" + text
    if "{query}" not in engine:
        engine = "https://duckduckgo.com/?q={query}"
    return engine.replace("{query}", urllib.parse.quote_plus(text))


def provider_choices() -> list[str]:
    return [PROVIDER_LABELS[kind] for kind in ("auto", *PROVIDER_SPECS)]


__all__ = [
    "ChatCancelled",
    "ChatRequest",
    "DEFAULT_SYSTEM_PROMPT",
    "PROVIDER_LABELS",
    "PROVIDER_SPECS",
    "Provider",
    "ProviderError",
    "ProviderSpec",
    "build_gemini_payload",
    "build_ollama_payload",
    "build_openai_payload",
    "build_system_prompt",
    "default_base_for",
    "default_model_for",
    "provider_choices",
    "resolve_provider",
    "stream_answer",
    "test_connection",
    "web_target",
]
