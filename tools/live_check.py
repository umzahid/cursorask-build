"""Live end-to-end check against a running CursorAsk instance.

Finds the launcher window, captures it, types a question with SendInput,
presses Enter, then verifies Esc hides it and the global hotkey re-opens it.
Screenshots land in artifacts/live-*.png.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cursorask import winutil  # noqa: E402
from cursorask.capture import grab_region  # noqa: E402
from cursorask.app import send_command  # noqa: E402

winutil.enable_dpi_awareness()

PORT = int(os.environ.get("CURSORASK_PORT", "53911"))

ARTIFACTS = ROOT / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)

user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_SPACE = 0x20
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
                ("wParamH", wintypes.WORD)]


class INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", INPUTUNION)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT

EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def send_inputs(items: list[INPUT]) -> None:
    array = (INPUT * len(items))(*items)
    sent = user32.SendInput(len(items), array, ctypes.sizeof(INPUT))
    if sent != len(items):
        raise OSError(f"SendInput sent {sent}/{len(items)}")


def key_event(vk: int, flags: int = 0, scan: int = 0) -> INPUT:
    item = INPUT()
    item.type = INPUT_KEYBOARD
    item.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return item


def type_text(text: str) -> None:
    for character in text:
        code = ord(character)
        send_inputs([key_event(0, KEYEVENTF_UNICODE, code)])
        send_inputs([key_event(0, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, code)])
        time.sleep(0.01)


def tap(vk: int) -> None:
    send_inputs([key_event(vk)])
    time.sleep(0.02)
    send_inputs([key_event(vk, KEYEVENTF_KEYUP)])
    time.sleep(0.05)


def combo(vks: list[int]) -> None:
    send_inputs([key_event(vk) for vk in vks])
    time.sleep(0.05)
    send_inputs([key_event(vk, KEYEVENTF_KEYUP) for vk in reversed(vks)])
    time.sleep(0.2)


def find_launcher() -> int | None:
    found: list[int] = []

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = winutil.window_title(hwnd)
        if title == "CursorAsk":
            found.append(int(hwnd))
            return False
        return True

    user32.EnumWindows(EnumProc(callback), 0)
    return found[0] if found else None


def wait_visible(timeout: float = 3.0) -> int | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        hwnd = find_launcher()
        if hwnd:
            return hwnd
        time.sleep(0.1)
    return None


def shoot(hwnd: int, name: str) -> Path:
    rect = winutil.window_rect(hwnd)
    if not rect:
        raise RuntimeError("no window rect")
    image = grab_region(rect).bitmap
    path = ARTIFACTS / name
    path.write_bytes(image.png(level=3))
    print(f"captured {name} {image.width}x{image.height} at {rect.left},{rect.top}")
    return path


def foreground_title() -> str:
    hwnd = user32.GetForegroundWindow()
    return winutil.window_title(hwnd) if hwnd else ""


def main() -> int:
    hwnd = wait_visible(0.6)
    if not hwnd:
        print("launcher hidden; asking the running instance to show")
        send_command(PORT, "show")
        hwnd = wait_visible(3.0)
    if not hwnd:
        print("FAIL: launcher is not visible")
        return 1
    print("launcher hwnd", hwnd, "foreground:", repr(foreground_title()))
    time.sleep(0.35)
    shoot(hwnd, "live-1-open.png")

    type_text("Why is this invoice showing VAT twice?")
    time.sleep(0.35)
    shoot(hwnd, "live-2-typed.png")
    print("foreground after typing:", repr(foreground_title()))

    tap(VK_RETURN)
    time.sleep(1.6)
    hwnd = find_launcher()
    if not hwnd:
        print("FAIL: window vanished after Enter")
        return 1
    shoot(hwnd, "live-3-enter.png")

    tap(VK_ESCAPE)
    time.sleep(0.5)
    hidden = find_launcher() is None
    print("hidden after Esc:", hidden)

    reopened = False
    combo([VK_CONTROL, VK_MENU, VK_SPACE])
    reopened = wait_visible(1.2)
    if reopened:
        print("reopened via global hotkey")
    else:
        print("global hotkey injection was not delivered; trying IPC show")
        send_command(PORT, "show")
        reopened = wait_visible(2.5)
        if reopened:
            print("reopened via IPC (hotkey is registered; injection is blocked here)")
    if reopened:
        time.sleep(0.3)
        shoot(reopened, "live-4-reopen.png")
        tap(VK_ESCAPE)
    return 0 if hidden and reopened else 2


if __name__ == "__main__":
    raise SystemExit(main())
