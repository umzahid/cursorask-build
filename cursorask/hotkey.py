"""System-wide hotkeys.

Windows uses ``RegisterHotKey`` plus a physical-key polling fallback. macOS uses
``pynput``'s Quartz event tap (the packaged app asks for Accessibility
permission on first use).
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from ctypes import wintypes
from typing import Callable

LOG = logging.getLogger("cursorask.hotkey")

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

user32 = None
if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RWIN = 0x5C

_MODIFIERS = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "opt": MOD_ALT,
    "option": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "windows": MOD_WIN,
    "super": MOD_WIN,
    "meta": MOD_WIN,
    "cmd": MOD_WIN,
}

_KEYS: dict[str, int] = {
    "space": 0x20,
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "insert": 0x2D,
    "ins": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pgup": 0x21,
    "pagedown": 0x22,
    "pgdn": 0x22,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "comma": 0xBC,
    "period": 0xBE,
    "dot": 0xBE,
    "slash": 0xBF,
    "semicolon": 0xBA,
    "quote": 0xDE,
    "apostrophe": 0xDE,
    "backtick": 0xC0,
    "grave": 0xC0,
    "minus": 0xBD,
    "dash": 0xBD,
    "equal": 0xBB,
    "plus": 0xBB,
    "leftbracket": 0xDB,
    "rightbracket": 0xDD,
    "backslash": 0xDC,
    "printscreen": 0x2C,
}

_KEY_LABELS = {
    "space": "Space",
    "enter": "Enter",
    "return": "Enter",
    "tab": "Tab",
    "esc": "Esc",
    "escape": "Esc",
    "backspace": "Backspace",
    "delete": "Delete",
    "del": "Delete",
    "insert": "Insert",
    "ins": "Insert",
    "pageup": "PageUp",
    "pgup": "PageUp",
    "pagedown": "PageDown",
    "pgdn": "PageDown",
    "left": "Left",
    "up": "Up",
    "right": "Right",
    "down": "Down",
    "comma": ",",
    "period": ".",
    "dot": ".",
    "slash": "/",
    "semicolon": ";",
    "quote": "'",
    "apostrophe": "'",
    "backtick": "`",
    "grave": "`",
    "minus": "-",
    "dash": "-",
    "equal": "=",
    "plus": "=",
    "leftbracket": "[",
    "rightbracket": "]",
    "backslash": "\\",
    "printscreen": "PrintScreen",
}

_MOD_LABELS = (
    [(MOD_WIN, "Command"), (MOD_CONTROL, "Control"), (MOD_ALT, "Option"),
     (MOD_SHIFT, "Shift")]
    if IS_MAC else
    [(MOD_WIN, "Win"), (MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"),
     (MOD_SHIFT, "Shift")]
)


def parse_hotkey(spec: str) -> tuple[int, int]:
    """Parse ``ctrl+alt+space`` into (MOD_* flags, virtual key code).

    Raises ValueError with a human-friendly message on bad input.
    """
    if not spec or not str(spec).strip():
        raise ValueError("Enter a hotkey, for example Ctrl+Alt+Space.")
    parts = [p.strip().lower() for p in str(spec).replace("-", "+").split("+") if p.strip()]
    if not parts:
        raise ValueError("Enter a hotkey, for example Ctrl+Alt+Space.")

    mods = 0
    key: str | None = None
    for part in parts:
        if part in _MODIFIERS:
            mods |= _MODIFIERS[part]
            continue
        if key is not None:
            raise ValueError(f"'{spec}' has more than one non-modifier key.")
        key = part

    if key is None:
        raise ValueError("Add a key to the modifiers, for example Ctrl+Alt+Space.")

    vk: int
    if key in _KEYS:
        vk = _KEYS[key]
    elif len(key) == 1 and ("a" <= key <= "z" or "0" <= key <= "9"):
        vk = ord(key.upper())
    elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    elif key.startswith("num") and key[3:].isdigit() and 0 <= int(key[3:]) <= 9:
        vk = 0x60 + int(key[3:])
    else:
        raise ValueError(
            f"Unknown key '{key}'. Try letters, numbers, F1–F24, Space or Enter."
        )

    if mods == 0 and not (key.startswith("f") and len(key) <= 3):
        raise ValueError("Use at least one modifier (Ctrl, Alt, Shift or Win).")
    return mods, vk


def pretty_hotkey(spec: str) -> str:
    """Return a display form such as ``Ctrl + Alt + Space`` for a spec."""
    try:
        mods, vk = parse_hotkey(spec)
    except ValueError:
        return str(spec)
    parts = [label for flag, label in _MOD_LABELS if mods & flag]
    parts.append(_key_label(vk))
    return " + ".join(parts)


def _key_label(vk: int) -> str:
    for name, code in _KEYS.items():
        if code == vk:
            return _KEY_LABELS.get(name, name.title())
    if 0x41 <= vk <= 0x5A:
        return chr(vk)
    if 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x70 + 1}"
    return f"0x{vk:02X}"


class _WindowsHotkeyManager:
    """Registers one or more candidate hotkeys and reports via callback.

    Only the first hotkey that registers successfully is active.  Callbacks are
    delivered on the manager's worker thread, so keep them tiny and thread-safe.
    """

    def __init__(self, specs: list[str], on_hotkey: Callable[[str], None]):
        self._specs = list(specs)
        self._on_hotkey = on_hotkey
        self.registered: str = ""
        self.error: str = ""
        self.ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._active_ids: dict[int, str] = {}
        self._stop = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="CursorAskHotkeys",
                                        daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread:
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        last_error = ""
        for index, spec in enumerate(self._specs):
            try:
                mods, vk = parse_hotkey(spec)
            except ValueError as exc:
                last_error = str(exc)
                continue
            hotkey_id = 0xC0DE0000 + index
            if user32.RegisterHotKey(None, hotkey_id, mods | MOD_NOREPEAT, vk):
                self._active_ids[hotkey_id] = spec
                self.registered = spec
                break
            err = ctypes.get_last_error() or 0
            last_error = ("That shortcut is already used by Windows or another app."
                          if err == 1409 else f"Could not register shortcut (error {err}).")
        if not self.registered:
            self.error = last_error or "Could not register a global hotkey."
            LOG.warning("Hotkey registration failed: %s", self.error)
        else:
            LOG.info("Registered global hotkey %s (%s)", self.registered,
                     pretty_hotkey(self.registered))
        self.ready.set()

        msg = wintypes.MSG()
        try:
            while not self._stop.is_set():
                result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if result <= 0:
                    if result < 0:
                        LOG.warning("Hotkey message loop stopped with an error")
                    break
                if msg.message == WM_HOTKEY:
                    spec = self._active_ids.get(int(msg.wParam))
                    if spec:
                        LOG.info("Hotkey pressed: %s", spec)
                        try:
                            self._on_hotkey(spec)
                        except Exception:
                            LOG.exception("Hotkey callback failed")
        finally:
            for hotkey_id in self._active_ids:
                user32.UnregisterHotKey(None, hotkey_id)
            self._active_ids.clear()


class HotkeyPoller(threading.Thread):
    """Fallback activation that reads the physical key state.

    ``RegisterHotKey`` is the primary path, but some IMEs, keyboard hooks and
    elevated foreground windows prevent ``WM_HOTKEY`` from arriving.  Watching
    the key state for the exact chord still sees the keys in that situation.
    """

    def __init__(self, specs: list[str], on_hotkey: Callable[[str], None],
                 interval: float = 0.025,
                 key_state: Callable[[int], bool] | None = None):
        super().__init__(name="CursorAskHotkeyPoller", daemon=True)
        self._on_hotkey = on_hotkey
        self._interval = max(0.005, float(interval))
        self._key_state = key_state or _async_key_down
        self._bindings: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        for spec in specs:
            if not spec or spec in seen:
                continue
            seen.add(spec)
            try:
                mods, vk = parse_hotkey(spec)
            except ValueError:
                continue
            self._bindings.append((spec, mods, vk))
        self._was_down: dict[str, bool] = {
            spec: False for spec, _mods, _vk in self._bindings}
        self._stop_event = threading.Event()

    def _modifiers_down(self, mods: int) -> bool:
        if mods & MOD_CONTROL and not self._key_state(VK_CONTROL):
            return False
        if mods & MOD_ALT and not self._key_state(VK_MENU):
            return False
        if mods & MOD_SHIFT and not self._key_state(VK_SHIFT):
            return False
        if mods & MOD_WIN and not (self._key_state(VK_LWIN)
                                   or self._key_state(VK_RWIN)):
            return False
        return True

    def _down(self, mods: int, vk: int) -> bool:
        return bool(self._key_state(vk) and self._modifiers_down(mods))

    def run(self) -> None:
        # Never fire for a chord that was already held at startup.
        for spec, mods, vk in self._bindings:
            try:
                self._was_down[spec] = self._down(mods, vk)
            except Exception:
                self._was_down[spec] = False
        while not self._stop_event.is_set():
            for spec, mods, vk in self._bindings:
                try:
                    down = self._down(mods, vk)
                except Exception:
                    continue
                if down and not self._was_down[spec]:
                    LOG.info("Hotkey detected by polling: %s", spec)
                    try:
                        self._on_hotkey(spec)
                    except Exception:
                        LOG.exception("Polled hotkey callback failed")
                self._was_down[spec] = down
            self._stop_event.wait(self._interval)

    def stop(self) -> None:
        self._stop_event.set()
        self.join(timeout=1.0)


def _async_key_down(vk: int) -> bool:
    if not IS_WINDOWS:
        return False
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


# ---------------------------------------------------------------------------
# macOS backend
# ---------------------------------------------------------------------------

_PYNPUT_MODIFIERS = {
    MOD_CONTROL: "<ctrl>",
    MOD_ALT: "<alt>",
    MOD_SHIFT: "<shift>",
    MOD_WIN: "<cmd>",
}

_PYNPUT_SPECIAL = {
    "space": "<space>",
    "enter": "<enter>",
    "return": "<enter>",
    "tab": "<tab>",
    "esc": "<esc>",
    "escape": "<esc>",
    "backspace": "<backspace>",
    "delete": "<delete>",
    "del": "<delete>",
    "insert": "<insert>",
    "home": "<home>",
    "end": "<end>",
    "pageup": "<page_up>",
    "pgup": "<page_up>",
    "pagedown": "<page_down>",
    "pgdn": "<page_down>",
    "left": "<left>",
    "up": "<up>",
    "right": "<right>",
    "down": "<down>",
    "comma": ",",
    "period": ".",
    "dot": ".",
    "slash": "/",
    "semicolon": ";",
    "quote": "'",
    "apostrophe": "'",
    "backtick": "`",
    "grave": "`",
    "minus": "-",
    "dash": "-",
    "equal": "=",
    "plus": "=",
    "leftbracket": "[",
    "rightbracket": "]",
    "backslash": "\\",
}


def _pynput_combo(spec: str) -> str:
    """Translate CursorAsk's ``ctrl+alt+r`` syntax to pynput's HotKey syntax."""
    parse_hotkey(spec)  # validate using the same rules as Windows
    parts = [part.strip().lower() for part in
             str(spec).replace("-", "+").split("+") if part.strip()]
    mods: list[str] = []
    key_token = ""
    for part in parts:
        if part in _MODIFIERS:
            token = _PYNPUT_MODIFIERS.get(_MODIFIERS[part])
            if token and token not in mods:
                mods.append(token)
        else:
            key_token = part
    if not key_token:
        raise ValueError("Add a key to the modifiers, for example Ctrl+Alt+Space.")
    if key_token in _PYNPUT_SPECIAL:
        key = _PYNPUT_SPECIAL[key_token]
    elif len(key_token) == 1 and (
            "a" <= key_token <= "z" or "0" <= key_token <= "9"):
        key = key_token
    elif key_token.startswith("f") and key_token[1:].isdigit():
        key = f"<{key_token}>"
    elif key_token.startswith("num") and key_token[3:].isdigit():
        key = f"<{key_token}>"
    else:
        raise ValueError(
            f"The macOS build does not support the key '{key_token}'.")
    return "+".join([*mods, key])


class _MacHotkeyManager:
    """Global hotkeys through pynput's macOS event tap.

    macOS requires CursorAsk to be enabled in System Settings → Privacy &
    Security → Accessibility (and Input Monitoring on some versions). The first
    time the app runs, macOS shows a permission alert.
    """

    def __init__(self, specs: list[str], on_hotkey: Callable[[str], None]):
        self._specs = list(specs)
        self._on_hotkey = on_hotkey
        self.registered: str = ""
        self.error: str = ""
        self.ready = threading.Event()
        self._listener = None
        self._stop = threading.Event()
        self._active: dict[str, str] = {}

    def start(self) -> None:
        if self._listener is not None:
            return
        try:
            from pynput import keyboard
        except Exception as exc:
            self.error = ("Global hotkeys need the pynput package on macOS "
                          f"({exc}).")
            LOG.warning(self.error)
            self.ready.set()
            return
        mapping: dict[str, Callable[[], None]] = {}
        for spec in self._specs:
            try:
                combo = _pynput_combo(spec)
            except ValueError as exc:
                LOG.warning("Skipping macOS hotkey %s: %s", spec, exc)
                continue
            if combo in mapping:
                continue
            mapping[combo] = (lambda s=spec: self._fire(s))
            self._active[combo] = spec
        if not mapping:
            self.error = "No usable global hotkey was configured for macOS."
            LOG.warning(self.error)
            self.ready.set()
            return
        try:
            self._listener = keyboard.GlobalHotKeys(mapping)
            self._listener.start()
            self.registered = next(iter(self._active.values()))
            LOG.info("Registered macOS global hotkey %s (%s)",
                     self.registered, pretty_hotkey(self.registered))
        except Exception as exc:
            self.error = ("Could not start the macOS hotkey listener. Grant "
                          "CursorAsk Accessibility permission in System Settings "
                          f"→ Privacy & Security. ({exc})")
            LOG.warning(self.error)
        finally:
            self.ready.set()

    def _fire(self, spec: str) -> None:
        if self._stop.is_set():
            return
        LOG.info("Hotkey pressed: %s", spec)
        try:
            self._on_hotkey(spec)
        except Exception:
            LOG.exception("Hotkey callback failed")

    def stop(self) -> None:
        self._stop.set()
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None


if IS_WINDOWS:
    HotkeyManager = _WindowsHotkeyManager
else:
    HotkeyManager = _MacHotkeyManager


__all__ = [
    "HotkeyManager",
    "HotkeyPoller",
    "parse_hotkey",
    "pretty_hotkey",
    "IS_WINDOWS",
    "IS_MAC",
    "MOD_ALT",
    "MOD_CONTROL",
    "MOD_SHIFT",
    "MOD_WIN",
]
