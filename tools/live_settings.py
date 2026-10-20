"""Live settings-dialog check: Ctrl+, opens it, Ctrl+Enter saves and closes."""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cursorask import winutil  # noqa: E402
from cursorask.app import send_command  # noqa: E402
from cursorask.capture import grab_region  # noqa: E402

winutil.enable_dpi_awareness()
user32 = ctypes.WinDLL("user32", use_last_error=True)

VK_CONTROL = 0x11
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
VK_COMMA = 0xBC


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
                ("wParamH", wintypes.WORD)]


class INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", INPUTUNION)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def event(vk: int, up: bool = False) -> INPUT:
    item = INPUT()
    item.type = 1
    item.ki = KEYBDINPUT(vk, 0, 0x0002 if up else 0, 0, 0)
    return item


def combo(*vks: int) -> None:
    items = [event(vk) for vk in vks]
    array = (INPUT * len(items))(*items)
    user32.SendInput(len(items), array, ctypes.sizeof(INPUT))
    time.sleep(0.06)
    items = [event(vk, True) for vk in reversed(vks)]
    array = (INPUT * len(items))(*items)
    user32.SendInput(len(items), array, ctypes.sizeof(INPUT))
    time.sleep(0.15)


def find(title: str) -> int | None:
    found: list[int] = []

    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd) and winutil.window_title(hwnd) == title:
            found.append(int(hwnd))
            return False
        return True

    user32.EnumWindows(EnumProc(callback), 0)
    return found[0] if found else None


def wait_for(title: str, timeout: float = 3.0) -> int | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        hwnd = find(title)
        if hwnd:
            return hwnd
        time.sleep(0.1)
    return None


def shoot(hwnd: int, name: str) -> None:
    rect = winutil.window_rect(hwnd)
    if not rect:
        print("no rect for", name)
        return
    image = grab_region(rect).bitmap
    (ROOT / "artifacts").mkdir(exist_ok=True)
    target = ROOT / "artifacts" / name
    target.write_bytes(image.png(level=3))
    print("captured", name, image.width, "x", image.height)


def main() -> int:
    launcher = find("CursorAsk")
    if not launcher:
        send_command(53911, "show")
        launcher = wait_for("CursorAsk", 3.0)
    if not launcher:
        print("FAIL: launcher not visible")
        return 1
    time.sleep(0.4)
    combo(VK_CONTROL, VK_COMMA)
    settings = wait_for("CursorAsk Settings", 3.0)
    if not settings:
        print("FAIL: settings did not open")
        return 2
    time.sleep(0.4)
    print("settings foreground:", winutil.window_title(user32.GetForegroundWindow()))
    shoot(settings, "live-5-settings.png")

    combo(VK_CONTROL, VK_RETURN)
    time.sleep(0.8)
    closed = find("CursorAsk Settings") is None
    print("settings closed after Ctrl+Enter:", closed)
    if not closed:
        return 3
    if find("CursorAsk"):
        shoot(find("CursorAsk"), "live-6-after-save.png")
    combo(VK_ESCAPE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
