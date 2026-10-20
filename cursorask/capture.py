"""Screen capture for Windows and macOS.

Windows grabs pixels through GDI. macOS shells out to the built-in
``screencapture`` tool and decodes the PNG with Pillow (bundled with the macOS
build). Both backends return the same tightly packed RGB :class:`Bitmap`, so the
rest of CursorAsk stays platform-neutral. PNG encoding is dependency-free.
"""

from __future__ import annotations

import ctypes
import os
import struct
import subprocess
import sys
import tempfile
import zlib
from ctypes import wintypes
from dataclasses import dataclass

from .winutil import (IS_MAC, IS_WINDOWS, Monitor, Rect, monitor_for_cursor,
                      window_rect)

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
else:  # pragma: no cover - exercised on macOS
    user32 = gdi32 = None

DIB_RGB_COLORS = 0
BI_RGB = 0
SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
HALFTONE = 4

if IS_WINDOWS:
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateDIBSection.restype = wintypes.HANDLE
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
    ]
    gdi32.SelectObject.restype = wintypes.HANDLE
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]
    gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wintypes.HDC,
                             ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.StretchBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, wintypes.HDC,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, wintypes.DWORD]
    gdi32.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.SetBrushOrgEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_void_p]


class CaptureError(Exception):
    """Raised when the platform will not hand us a framebuffer."""


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER),
                ("bmiColors", wintypes.DWORD * 3)]


@dataclass(frozen=True)
class Bitmap:
    """A top-down RGB image (3 bytes per pixel, no row padding)."""

    width: int
    height: int
    rgb: bytes

    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height

    def crop(self, left: int, top: int, width: int, height: int) -> "Bitmap":
        left = max(0, min(self.width, left))
        top = max(0, min(self.height, top))
        width = max(1, min(self.width - left, width))
        height = max(1, min(self.height - top, height))
        if (left, top, width, height) == (0, 0, self.width, self.height):
            return self
        stride = self.width * 3
        rows = [
            self.rgb[(top + row) * stride + left * 3:
                     (top + row) * stride + (left + width) * 3]
            for row in range(height)
        ]
        return Bitmap(width, height, b"".join(rows))

    def scaled(self, max_width: int, max_height: int) -> "Bitmap":
        """Downscale (never upscale) preserving aspect ratio."""
        if self.width <= max_width and self.height <= max_height:
            return self
        ratio = min(max_width / self.width, max_height / self.height)
        target_w = max(1, int(self.width * ratio))
        target_h = max(1, int(self.height * ratio))
        try:
            if IS_WINDOWS:
                return _stretch(self, target_w, target_h)
            return _scale_pillow(self, target_w, target_h)
        except CaptureError:
            return _scale_nearest(self, target_w, target_h)

    def thumbnail(self, max_width: int, max_height: int) -> "Bitmap":
        ratio = min(max_width / self.width, max_height / self.height)
        target_w = max(1, round(self.width * ratio))
        target_h = max(1, round(self.height * ratio))
        if (target_w, target_h) == (self.width, self.height):
            return self
        try:
            if IS_WINDOWS:
                return _stretch(self, target_w, target_h)
            return _scale_pillow(self, target_w, target_h)
        except CaptureError:
            return _scale_nearest(self, target_w, target_h)

    def png(self, level: int = 6) -> bytes:
        return encode_png(self.rgb, self.width, self.height, level=level)


@dataclass(frozen=True)
class Capture:
    bitmap: Bitmap
    monitor: Monitor
    source: str  # "screen" or "window"
    window_title: str = ""

    @property
    def label(self) -> str:
        if self.source == "region":
            return f"Region · {self.bitmap.width}×{self.bitmap.height}"
        if self.source == "window" and self.window_title:
            return f"Window · {self.bitmap.width}×{self.bitmap.height}"
        return f"Screen · {self.bitmap.width}×{self.bitmap.height}"


def _new_dib(hdc: int, width: int, height: int) -> tuple[int, ctypes.c_void_p]:
    bmi = BITMAPINFO()
    header = bmi.bmiHeader
    header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    header.biWidth = width
    header.biHeight = -height  # top-down
    header.biPlanes = 1
    header.biBitCount = 32
    header.biCompression = BI_RGB
    bits = ctypes.c_void_p()
    hbmp = gdi32.CreateDIBSection(hdc, ctypes.byref(bmi), DIB_RGB_COLORS,
                                  ctypes.byref(bits), None, 0)
    if not hbmp or not bits:
        raise CaptureError("Windows could not allocate an image buffer.")
    return hbmp, bits


def _read_rgb(bits: ctypes.c_void_p, width: int, height: int) -> bytes:
    """Convert a top-down BGRA DIB buffer into tightly packed RGB."""
    raw = ctypes.string_at(bits, width * height * 4)
    rgb = bytearray(width * height * 3)
    rgb[0::3] = raw[2::4]
    rgb[1::3] = raw[1::4]
    rgb[2::3] = raw[0::4]
    return bytes(rgb)


def _grab(left: int, top: int, width: int, height: int) -> Bitmap:
    if width <= 0 or height <= 0:
        raise CaptureError("The selected area is empty.")
    screen_dc = user32.GetDC(None)
    if not screen_dc:
        raise CaptureError("Could not access the screen.")
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    hbmp = old = None
    try:
        if not mem_dc:
            raise CaptureError("Could not create a drawing surface.")
        hbmp, bits = _new_dib(mem_dc, width, height)
        old = gdi32.SelectObject(mem_dc, hbmp)
        flags = SRCCOPY | CAPTUREBLT
        if not gdi32.BitBlt(mem_dc, 0, 0, width, height, screen_dc,
                            left, top, flags):
            # Some drivers reject CAPTUREBLT; plain SRCCOPY is the fallback.
            if not gdi32.BitBlt(mem_dc, 0, 0, width, height, screen_dc,
                                left, top, SRCCOPY):
                raise CaptureError("Windows did not return a screen image.")
        return Bitmap(width, height, _read_rgb(bits, width, height))
    finally:
        if mem_dc:
            if old:
                gdi32.SelectObject(mem_dc, old)
            if hbmp:
                gdi32.DeleteObject(hbmp)
            gdi32.DeleteDC(mem_dc)
        if screen_dc:
            user32.ReleaseDC(None, screen_dc)


def _stretch(bitmap: Bitmap, width: int, height: int) -> Bitmap:
    source_dc = gdi32.CreateCompatibleDC(None)
    target_dc = gdi32.CreateCompatibleDC(None)
    source_bmp = target_bmp = None
    source_old = target_old = None
    try:
        if not source_dc or not target_dc:
            raise CaptureError("Could not create scaling surfaces.")
        source_bmp, source_bits = _new_dib(source_dc, bitmap.width, bitmap.height)
        # The DIB is BGRA; expand the tightly packed RGB source once.
        count = bitmap.width * bitmap.height
        bgra = bytearray(count * 4)
        bgra[0::4] = bitmap.rgb[2::3]
        bgra[1::4] = bitmap.rgb[1::3]
        bgra[2::4] = bitmap.rgb[0::3]
        bgra[3::4] = b"\xff" * count
        ctypes.memmove(source_bits, bytes(bgra), len(bgra))
        source_old = gdi32.SelectObject(source_dc, source_bmp)

        target_bmp, target_bits = _new_dib(target_dc, width, height)
        target_old = gdi32.SelectObject(target_dc, target_bmp)

        gdi32.SetStretchBltMode(target_dc, HALFTONE)
        gdi32.SetBrushOrgEx(target_dc, 0, 0, None)
        ok = gdi32.StretchBlt(
            target_dc, 0, 0, width, height,
            source_dc, 0, 0, bitmap.width, bitmap.height, SRCCOPY,
        )
        if not ok:
            raise CaptureError("Windows could not resize the image.")
        return Bitmap(width, height, _read_rgb(target_bits, width, height))
    finally:
        if source_dc:
            if source_old:
                gdi32.SelectObject(source_dc, source_old)
            if source_bmp:
                gdi32.DeleteObject(source_bmp)
            gdi32.DeleteDC(source_dc)
        if target_dc:
            if target_old:
                gdi32.SelectObject(target_dc, target_old)
            if target_bmp:
                gdi32.DeleteObject(target_bmp)
            gdi32.DeleteDC(target_dc)


def _scale_pillow(bitmap: Bitmap, width: int, height: int) -> Bitmap:
    """Smooth scaling for the macOS backend (Pillow ships with the app)."""
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover - macOS package includes it
        raise CaptureError("Pillow is required for image scaling on macOS.") from exc
    image = Image.frombytes("RGB", (bitmap.width, bitmap.height), bitmap.rgb)
    image = image.resize((width, height), Image.LANCZOS)
    return Bitmap(width, height, image.tobytes())


def _scale_nearest(bitmap: Bitmap, width: int, height: int) -> Bitmap:
    """Pure-Python fallback used only if native scaling fails."""
    src = bitmap.rgb
    stride = bitmap.width * 3
    out = bytearray(width * height * 3)
    for y in range(height):
        sy = min(bitmap.height - 1, y * bitmap.height // height)
        row = sy * stride
        dst_row = y * width * 3
        for x in range(width):
            sx = min(bitmap.width - 1, x * bitmap.width // width)
            src_i = row + sx * 3
            dst_i = dst_row + x * 3
            out[dst_i:dst_i + 3] = src[src_i:src_i + 3]
    return Bitmap(width, height, bytes(out))


def _grab_mac(left: int, top: int, width: int, height: int) -> Bitmap:
    """Capture a screen rectangle in macOS points via ``screencapture``."""
    if width <= 0 or height <= 0:
        raise CaptureError("The selected area is empty.")
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover - macOS package includes it
        raise CaptureError("Pillow is required for screen capture on macOS.") from exc
    executable = "/usr/sbin/screencapture"
    if not os.path.exists(executable):
        raise CaptureError("The macOS screencapture tool was not found.")
    handle, name = tempfile.mkstemp(prefix="cursorask-", suffix=".png")
    os.close(handle)
    try:
        result = subprocess.run(
            [executable, "-x", "-t", "png", "-R",
             f"{int(left)},{int(top)},{int(width)},{int(height)}", name],
            capture_output=True, timeout=15,
        )
        if (result.returncode != 0 or not os.path.exists(name)
                or not os.path.getsize(name)):
            detail = result.stderr.decode("utf-8", "replace").strip()
            raise CaptureError(
                "macOS blocked screen capture. Allow CursorAsk in System "
                "Settings → Privacy & Security → Screen Recording."
                + (f" ({detail})" if detail else ""))
        with Image.open(name) as image:
            image = image.convert("RGB")
            if image.size != (width, height):
                image = image.resize((width, height), Image.LANCZOS)
            return Bitmap(width, height, image.tobytes())
    except subprocess.TimeoutExpired as exc:
        raise CaptureError("macOS screen capture timed out.") from exc
    finally:
        try:
            os.unlink(name)
        except OSError:
            pass


def grab_monitor(monitor: Monitor | None = None) -> Capture:
    mon = monitor or monitor_for_cursor()
    rect = mon.bounds
    if IS_MAC:
        bitmap = _grab_mac(rect.left, rect.top, rect.width, rect.height)
    elif IS_WINDOWS:
        bitmap = _grab(rect.left, rect.top, rect.width, rect.height)
    else:
        raise CaptureError("Screen capture is not supported on this platform.")
    return Capture(bitmap=bitmap, monitor=mon, source="screen")


def grab_region(rect: Rect, monitor: Monitor | None = None) -> Capture:
    mon = monitor or monitor_for_cursor()
    clipped = Rect(
        max(rect.left, mon.bounds.left),
        max(rect.top, mon.bounds.top),
        min(rect.right, mon.bounds.right),
        min(rect.bottom, mon.bounds.bottom),
    )
    if clipped.width <= 0 or clipped.height <= 0:
        raise CaptureError("The selected area is empty.")
    if IS_MAC:
        full = grab_monitor(mon)
        bitmap = full.bitmap.crop(
            clipped.left - mon.bounds.left, clipped.top - mon.bounds.top,
            clipped.width, clipped.height)
    elif IS_WINDOWS:
        bitmap = _grab(clipped.left, clipped.top, clipped.width, clipped.height)
    else:
        raise CaptureError("Screen capture is not supported on this platform.")
    return Capture(bitmap=bitmap, monitor=mon, source="screen")


def grab_window(hwnd: int, monitor: Monitor | None = None) -> Capture | None:
    if not IS_WINDOWS:
        return None
    rect = window_rect(hwnd)
    if not rect or rect.width < 80 or rect.height < 60:
        return None
    mon = monitor or monitor_for_cursor()
    clipped = Rect(
        max(rect.left, mon.bounds.left),
        max(rect.top, mon.bounds.top),
        min(rect.right, mon.bounds.right),
        min(rect.bottom, mon.bounds.bottom),
    )
    if clipped.width < 80 or clipped.height < 60:
        return None
    bitmap = _grab(clipped.left, clipped.top, clipped.width, clipped.height)
    from .winutil import window_title  # local import keeps the capture core lean
    return Capture(bitmap=bitmap, monitor=mon, source="window",
                   window_title=window_title(hwnd))


# ---------------------------------------------------------------------------
# PNG encoding
# ---------------------------------------------------------------------------

def _chunk(kind: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))


def encode_png(rgb: bytes, width: int, height: int, level: int = 6) -> bytes:
    """Encode tightly packed RGB bytes as a PNG (filter 0 per scanline)."""
    stride = width * 3
    if len(rgb) < stride * height:
        raise ValueError("Not enough pixel data for the given image size.")
    raw = bytearray((stride + 1) * height)
    for y in range(height):
        dst = y * (stride + 1)
        raw[dst] = 0
        raw[dst + 1:dst + 1 + stride] = rgb[y * stride:(y + 1) * stride]
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), level))
            + _chunk(b"IEND", b""))
