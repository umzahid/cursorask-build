"""Portable configuration for CursorAsk.

The app deliberately keeps its config next to the code so it can be copied
around like a small utility.  Environment variables are also honoured for API
keys so users do not have to write secrets to disk.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

APP_NAME = "CursorAsk"
VERSION = "1.2.1"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
IS_FROZEN = bool(getattr(sys, "frozen", False))

# macOS reserves Control+Option+Space for input-source switching (and
# Control+Option is the VoiceOver modifier). Use a separate, non-conflicting
# default on macOS while keeping the Windows behavior unchanged.
DEFAULT_HOTKEY = "ctrl+shift+space" if sys.platform == "darwin" else "ctrl+alt+space"
DEFAULT_REGION_HOTKEY = "ctrl+shift+r" if sys.platform == "darwin" else "ctrl+alt+r"
DEFAULT_VOICE_HOTKEY = "ctrl+shift+v" if sys.platform == "darwin" else "ctrl+alt+v"

PROVIDERS = ("auto", "openai", "deepseek", "gemini", "ollama", "custom")

ENV_KEYS: dict[str, tuple[str, ...]] = {
    "openai": ("OPENAI_API_KEY",),
    "deepseek": ("DEEPSEEK_API_KEY",),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "custom": ("CURSORASK_API_KEY",),
    "ollama": (),
}

DEFAULT_MODELS: dict[str, str] = {
    "openai": "gpt-4o-mini",
    "deepseek": "deepseek-chat",
    "gemini": "gemini-2.5-flash",
    "ollama": "llava",
    "custom": "",
}

DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
    "ollama": "http://127.0.0.1:11434",
    "custom": "",
}

DEFAULTS: dict[str, Any] = {
    # trigger
    "hotkey": DEFAULT_HOTKEY,
    "region_hotkey": DEFAULT_REGION_HOTKEY,
    "voice_hotkey": DEFAULT_VOICE_HOTKEY,
    # voice agent
    "voice_enabled": True,
    "voice_auto_speak": True,
    "voice_name": "nova",
    "voice_language": "",
    "voice_stt_model": "gpt-4o-mini-transcribe",
    "voice_tts_model": "gpt-4o-mini-tts",
    "voice_base_url": "https://api.openai.com/v1",
    "voice_max_seconds": 15,
    # model
    "provider": "auto",
    "model": "",
    "api_key": "",
    "base_url": "",
    "temperature": 0.3,
    "max_tokens": 1200,
    "timeout": 120,
    "system_prompt": "",
    # screen context
    "auto_capture": True,
    "capture_active_window": False,
    "send_screenshots": True,
    "max_image_dim": 1400,
    # experience
    "web_engine": "https://duckduckgo.com/?q={query}",
    "save_history": False,
    "startup_toast": True,
    "hide_on_focus_loss": True,
    "port": 53911,
}


class ConfigError(Exception):
    """Raised when a config file cannot be parsed."""


def _as_bool(value: Any, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    if isinstance(value, (int, float)):
        return bool(value)
    return fallback


def _as_int(value: Any, fallback: int, low: int, high: int) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, result))


def _as_float(value: Any, fallback: float, low: float, high: float) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, result))


def normalize(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Return a validated config dict containing every known key."""
    data = dict(DEFAULTS)
    if isinstance(raw, dict):
        data.update({k: v for k, v in raw.items() if k in DEFAULTS})

    hotkey = str(data.get("hotkey") or DEFAULTS["hotkey"]).strip().lower()
    data["hotkey"] = hotkey or DEFAULTS["hotkey"]
    region_hotkey = str(
        data.get("region_hotkey") or DEFAULTS["region_hotkey"]).strip().lower()
    data["region_hotkey"] = region_hotkey or DEFAULTS["region_hotkey"]
    voice_hotkey = str(
        data.get("voice_hotkey") or DEFAULTS["voice_hotkey"]).strip().lower()
    data["voice_hotkey"] = voice_hotkey or DEFAULTS["voice_hotkey"]

    provider = str(data.get("provider") or "auto").strip().lower()
    data["provider"] = provider if provider in PROVIDERS else "auto"

    for key in ("model", "api_key", "base_url", "system_prompt", "web_engine"):
        data[key] = str(data.get(key) or "").strip()
    data["base_url"] = data["base_url"].rstrip("/")
    for key in ("voice_name", "voice_language", "voice_stt_model",
                "voice_tts_model", "voice_base_url"):
        data[key] = str(data.get(key) or DEFAULTS[key]).strip()
    data["voice_base_url"] = data["voice_base_url"].rstrip("/")

    data["temperature"] = _as_float(data.get("temperature"), 0.3, 0.0, 2.0)
    data["max_tokens"] = _as_int(data.get("max_tokens"), 1200, 64, 8192)
    data["timeout"] = _as_int(data.get("timeout"), 120, 10, 600)
    data["max_image_dim"] = _as_int(data.get("max_image_dim"), 1400, 400, 4096)
    data["voice_max_seconds"] = _as_int(
        data.get("voice_max_seconds"), 15, 3, 30)
    data["port"] = _as_int(data.get("port"), 53911, 1024, 65535)

    for key in ("auto_capture", "capture_active_window", "save_history",
                "startup_toast", "hide_on_focus_loss", "send_screenshots",
                "voice_enabled", "voice_auto_speak"):
        data[key] = _as_bool(data.get(key), DEFAULTS[key])

    if "{query}" not in data["web_engine"]:
        data["web_engine"] = DEFAULTS["web_engine"]

    return data


def resource_path(relative: str) -> Path:
    """Locate bundled assets both in source checkouts and frozen apps."""
    base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) \
        if IS_FROZEN else PROJECT_ROOT
    return base / relative


def user_config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_config_path() -> Path:
    override = os.environ.get("CURSORASK_CONFIG", "").strip()
    if override:
        return Path(override).expanduser()
    if IS_FROZEN:
        return user_config_dir() / "config.json"
    return PROJECT_ROOT / "config.json"


def data_dir() -> Path:
    """Writable directory for logs/history."""
    override = os.environ.get("CURSORASK_DATA", "").strip()
    candidates = [Path(override).expanduser()] if override else []
    if IS_FROZEN:
        if sys.platform == "win32":
            local = os.environ.get("LOCALAPPDATA")
            candidates.append(Path(local) / APP_NAME if local
                              else user_config_dir())
        elif sys.platform == "darwin":
            candidates.append(Path.home() / "Library" / "Logs" / APP_NAME)
        else:
            state = os.environ.get("XDG_STATE_HOME")
            candidates.append(Path(state) / APP_NAME if state
                              else Path.home() / ".local" / "state" / APP_NAME)
        candidates.append(user_config_dir())
    else:
        candidates.append(PROJECT_ROOT / "data")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            candidates.append(Path(local) / APP_NAME)
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return candidate
        except OSError:
            continue
    return Path.cwd()


class Config:
    """A loaded config file plus its on-disk location."""

    def __init__(self, data: dict[str, Any], path: Path):
        prepared = dict(data or {})
        if sys.platform == "darwin":
            # Configs created before 1.1.1 contain the old mac defaults, which
            # collide with the system input-source shortcut. Migrate only those
            # exact defaults; a deliberately chosen custom shortcut is kept.
            old_hotkey = str(prepared.get("hotkey") or "").strip().lower()
            if old_hotkey in {"", "ctrl+alt+space"}:
                prepared["hotkey"] = DEFAULT_HOTKEY
            old_region = str(
                prepared.get("region_hotkey") or "").strip().lower()
            if old_region in {"", "ctrl+alt+r"}:
                prepared["region_hotkey"] = DEFAULT_REGION_HOTKEY
        self.data = normalize(prepared)
        self.path = path

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Config":
        config_path = Path(path).expanduser() if path else default_config_path()
        raw: dict[str, Any] = {}
        if config_path.exists():
            try:
                # utf-8-sig accepts files saved by Notepad with a BOM.
                raw = json.loads(config_path.read_text(encoding="utf-8-sig"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ConfigError(f"Could not read {config_path}: {exc}") from exc
            if not isinstance(raw, dict):
                raise ConfigError(f"{config_path} must contain a JSON object")
        return cls(raw, config_path)

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value
        self.data = normalize(self.data)

    def update(self, values: dict[str, Any]) -> None:
        self.data.update(values)
        self.data = normalize(self.data)

    def save(self) -> Path:
        """Atomically write the config next to the app."""
        self.data = normalize(self.data)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        os.replace(tmp, self.path)
        return self.path

    def key_for(self, provider: str) -> str:
        """API key for a provider: config value first, then env vars."""
        provider = (provider or "").lower()
        own_key = str(self.get("api_key") or "").strip()
        configured_provider = str(self.get("provider") or "auto").lower()
        if own_key and configured_provider == provider:
            return own_key
        for name in ENV_KEYS.get(provider, ()):
            value = os.environ.get(name, "").strip()
            if value:
                return value
        if provider == "custom":
            return str(os.environ.get("CURSORASK_API_KEY", "")).strip()
        return ""

    def hinted_provider(self) -> str:
        """Best guess when the user has not chosen one in settings."""
        if self.get("provider") != "auto":
            return str(self.get("provider"))
        if self.get("api_key"):
            # A pasted key with provider "auto": assume OpenAI-compatible.
            return "openai"
        for provider in ("gemini", "openai", "deepseek"):
            if any(os.environ.get(name) for name in ENV_KEYS[provider]):
                return provider
        return ""


def history_path() -> Path:
    return data_dir() / "history.jsonl"
