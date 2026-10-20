"""Platform helpers: DPI, cursors, monitors, windows and focus.

Windows uses native Win32 via :mod:`ctypes`. macOS uses CoreGraphics/AppKit
(through PyObjC when available) and Tk's point-based geometry. The rest of the
UI only sees :class:`Rect`, :class:`Monitor` and a handful of helpers.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi")
else:  # pragma: no cover - exercised on macOS
    user32 = kernel32 = dwmapi = None


# ---------------------------------------------------------------------------
# Types and constants
# ---------------------------------------------------------------------------

MONITOR_DEFAULTTONEAREST = 2
GA_ROOT = 2
SW_SHOW = 5
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
HWND_TOPMOST = -1
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2
DWMWCP_DONOTROUND = 1
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35


if IS_WINDOWS:
    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    user32.GetDC.restype = wintypes.HDC
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.SetFocus.argtypes = [wintypes.HWND]
    user32.SetActiveWindow.argtypes = [wintypes.HWND]
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                             ctypes.c_void_p, wintypes.DWORD]
    dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                             ctypes.c_void_p, wintypes.DWORD]


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


@dataclass(frozen=True)
class Monitor:
    bounds: Rect
    work: Rect


# ---------------------------------------------------------------------------
# macOS geometry helpers (CoreGraphics / AppKit)
# ---------------------------------------------------------------------------

class _CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class _CGSize(ctypes.Structure):
    _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]


class _CGRect(ctypes.Structure):
    _fields_ = [("origin", _CGPoint), ("size", _CGSize)]


_cg = None
_cf = None
_cg_ready = False


def _coregraphics():
    global _cg, _cf, _cg_ready
    if _cg_ready:
        return _cg, _cf
    _cg_ready = True
    try:
        _cg = ctypes.CDLL(
            "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        _cf = ctypes.CDLL(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        _cg.CGEventCreate.argtypes = [ctypes.c_void_p]
        _cg.CGEventCreate.restype = ctypes.c_void_p
        _cg.CGEventGetLocation.argtypes = [ctypes.c_void_p]
        _cg.CGEventGetLocation.restype = _CGPoint
        _cf.CFRelease.argtypes = [ctypes.c_void_p]
        _cg.CGMainDisplayID.restype = ctypes.c_uint32
        _cg.CGDisplayBounds.argtypes = [ctypes.c_uint32]
        _cg.CGDisplayBounds.restype = _CGRect
    except (OSError, AttributeError):
        _cg = _cf = None
    return _cg, _cf


def _mac_cursor() -> tuple[int, int]:
    cg, cf = _coregraphics()
    if not cg:
        return 0, 0
    event = cg.CGEventCreate(None)
    if not event:
        return 0, 0
    try:
        point = cg.CGEventGetLocation(event)
        return int(point.x), int(point.y)
    finally:
        cf.CFRelease(event)


def _mac_monitors() -> list[Monitor]:
    """Screens converted from Cocoa's bottom-left space to top-left points."""
    try:  # PyObjC is installed on macOS for the hotkey listener.
        from AppKit import NSScreen
        screens = list(NSScreen.screens())
        if not screens:
            raise RuntimeError("no screens")
        main_height = float(screens[0].frame().size.height)
        monitors: list[Monitor] = []
        for screen in screens:
            frame = screen.frame()
            visible = screen.visibleFrame()
            left = float(frame.origin.x)
            top = main_height - (float(frame.origin.y) + float(frame.size.height))
            width = float(frame.size.width)
            height = float(frame.size.height)
            work_top = main_height - (
                float(visible.origin.y) + float(visible.size.height))
            work_height = float(visible.size.height)
            monitors.append(Monitor(
                bounds=Rect(int(left), int(top), int(left + width),
                            int(top + height)),
                work=Rect(int(visible.origin.x), int(work_top),
                          int(visible.origin.x + visible.size.width),
                          int(work_top + work_height)),
            ))
        return monitors
    except Exception:
        cg, _cf = _coregraphics()
        if not cg:
            return []
        display = cg.CGMainDisplayID()
        bounds = cg.CGDisplayBounds(display)
        rect = Rect(0, 0, int(bounds.size.width), int(bounds.size.height))
        return [Monitor(bounds=rect, work=rect)]


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

def enable_dpi_awareness() -> str:
    """Make the process DPI aware so screen pixels and Tk coordinates agree."""
    if IS_MAC:
        return "macos"
    if not IS_WINDOWS:
        return "none"
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per-monitor-v2"
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return "system"
    except (AttributeError, OSError):
        pass
    try:
        user32.SetProcessDPIAware()
        return "legacy"
    except (AttributeError, OSError):
        return "none"


def get_cursor_pos() -> tuple[int, int]:
    if IS_MAC:
        return _mac_cursor()
    if not IS_WINDOWS:
        return 0, 0
    point = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        return 0, 0
    return int(point.x), int(point.y)


def monitor_for_point(x: int, y: int) -> Monitor:
    if IS_MAC:
        monitors = _mac_monitors()
        if monitors:
            for monitor in monitors:
                if monitor.bounds.contains(x, y):
                    return monitor
            return monitors[0]
        return Monitor(Rect(0, 0, 1280, 800), Rect(0, 0, 1280, 800))
    if not IS_WINDOWS:
        return Monitor(Rect(0, 0, 1280, 800), Rect(0, 0, 1280, 800))
    point = wintypes.POINT(x, y)
    handle = user32.MonitorFromPoint(point, MONITOR_DEFAULTTONEAREST)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if not handle or not user32.GetMonitorInfoW(handle, ctypes.byref(info)):
        width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        rect = Rect(0, 0, width, height)
        return Monitor(bounds=rect, work=rect)
    mon = info.rcMonitor
    work = info.rcWork
    return Monitor(
        bounds=Rect(mon.left, mon.top, mon.right, mon.bottom),
        work=Rect(work.left, work.top, work.right, work.bottom),
    )


def monitor_for_cursor() -> Monitor:
    return monitor_for_point(*get_cursor_pos())


def window_rect(hwnd: int, extended_frame: bool = True) -> Rect | None:
    if not IS_WINDOWS or not hwnd:
        return None
    if not user32.IsWindow(hwnd):
        return None
    rect = wintypes.RECT()
    if extended_frame:
        try:
            if dwmapi.DwmGetWindowAttribute(
                    hwnd, DWMWA_EXTENDED_FRAME_BOUNDS,
                    ctypes.byref(rect), ctypes.sizeof(rect)) == 0:
                return Rect(rect.left, rect.top, rect.right, rect.bottom)
        except OSError:
            pass
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return Rect(rect.left, rect.top, rect.right, rect.bottom)
    return None


def window_under_cursor() -> tuple[int, Rect] | None:
    """Top-level window under the pointer (Windows only)."""
    if not IS_WINDOWS:
        return None
    x, y = get_cursor_pos()
    hwnd = user32.WindowFromPoint(wintypes.POINT(x, y))
    if not hwnd:
        return None
    root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
    rect = window_rect(root)
    if not rect or rect.width < 80 or rect.height < 60:
        return None
    return int(root), rect


def window_title(hwnd: int) -> str:
    if not IS_WINDOWS or not hwnd:
        return ""
    buffer = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value


def force_foreground(hwnd: int) -> bool:
    """Best-effort activation of the launcher window."""
    if IS_MAC:
        try:
            from AppKit import NSApplication
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            return True
        except Exception:
            return False
    if not IS_WINDOWS:
        return False
    try:
        user32.ShowWindow(hwnd, SW_SHOW)
        user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
        foreground = user32.GetForegroundWindow()
        our_thread = kernel32.GetCurrentThreadId()
        target_thread = 0
        if foreground:
            target_thread = user32.GetWindowThreadProcessId(foreground, None)
        attached = False
        if target_thread and target_thread != our_thread:
            attached = bool(user32.AttachThreadInput(our_thread, target_thread, True))
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.SetActiveWindow(hwnd)
        user32.SetFocus(hwnd)
        if attached:
            user32.AttachThreadInput(our_thread, target_thread, False)
        return int(user32.GetForegroundWindow() or 0) == int(hwnd)
    except OSError:
        return False


def foreground_is_ours(hwnds: set[int]) -> bool:
    """Whether one of our windows (or our app, on macOS) is frontmost."""
    if IS_MAC:
        try:
            from AppKit import NSApplication
            return bool(NSApplication.sharedApplication().isActive())
        except Exception:
            # Never auto-hide on an unknown frontmost state.
            return True
    if not IS_WINDOWS:
        return True
    foreground = user32.GetForegroundWindow()
    return bool(foreground) and int(foreground) in hwnds


def make_tool_window(hwnd: int) -> None:
    if not IS_WINDOWS:
        return
    try:
        if hasattr(user32, "GetWindowLongPtrW"):
            style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            style = (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style)
        else:  # pragma: no cover - 32-bit Python
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            style = (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
    except OSError:
        pass


def round_corners(hwnd: int, radius: bool = True) -> None:
    """Windows 11 rounded corners; macOS windows are already rounded."""
    if not IS_WINDOWS:
        return
    value = ctypes.c_int(DWMWCP_ROUND if radius else DWMWCP_DONOTROUND)
    try:
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE,
                                     ctypes.byref(value), ctypes.sizeof(value))
    except OSError:
        pass


def set_border_color(hwnd: int, color: int | None) -> None:
    if not IS_WINDOWS or color is None:
        return
    value = ctypes.c_uint(color)
    try:
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_BORDER_COLOR,
                                     ctypes.byref(value), ctypes.sizeof(value))
    except OSError:
        pass


def colorref(hex_color: str) -> int:
    value = hex_color.lstrip("#")
    if len(value) != 6:
        return 0
    red, green, blue = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    return (blue << 16) | (green << 8) | red


def geometry_string(width: int, height: int, x: int, y: int) -> str:
    """Tk geometry with signed offsets (works on monitors left of primary)."""
    return f"{int(width)}x{int(height)}{int(x):+d}{int(y):+d}"


def monitor_scale(x: int | None = None, y: int | None = None) -> float:
    if not IS_WINDOWS:
        return 1.0
    if x is None or y is None:
        x, y = get_cursor_pos()
    try:
        monitor = ctypes.windll.shcore.MonitorFromPoint(
            wintypes.POINT(x, y), MONITOR_DEFAULTTONEAREST)
        dpi_x = ctypes.c_uint(96)
        dpi_y = ctypes.c_uint(96)
        if ctypes.windll.shcore.GetDpiForMonitor(
                wintypes.HANDLE(monitor), 0, ctypes.byref(dpi_x),
                ctypes.byref(dpi_y)) == 0:
            return dpi_x.value / 96.0
    except (AttributeError, OSError):
        pass
    return 1.0


def set_app_user_model_id(app_id: str) -> None:
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except (AttributeError, OSError):
        pass
