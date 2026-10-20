"""Tests for the dependency-free PNG encoder and Windows capture helpers."""

from __future__ import annotations

import struct
import sys
import unittest
import zlib

from cursorask import winutil
from cursorask.capture import Bitmap, encode_png


def parse_png(data: bytes) -> tuple[int, int, bytes]:
    assert data.startswith(b"\x89PNG\r\n\x1a\n"), "missing PNG signature"
    position = 8
    width = height = 0
    idat = b""
    while position < len(data):
        length = struct.unpack(">I", data[position:position + 4])[0]
        kind = data[position + 4:position + 8]
        payload = data[position + 8:position + 8 + length]
        crc = struct.unpack(">I", data[position + 8 + length:position + 12 + length])[0]
        assert crc == zlib.crc32(kind + payload) & 0xFFFFFFFF, "bad chunk CRC"
        if kind == b"IHDR":
            width, height, depth, color = struct.unpack(">IIBB", payload[:10])
            assert depth == 8 and color == 2, "expected 8-bit RGB"
        elif kind == b"IDAT":
            idat += payload
        position += 12 + length
    return width, height, zlib.decompress(idat)


class PngTests(unittest.TestCase):
    def test_roundtrip_rgb(self) -> None:
        width, height = 3, 2
        rgb = bytes([
            255, 0, 0, 0, 255, 0, 0, 0, 255,
            10, 20, 30, 40, 50, 60, 70, 80, 90,
        ])
        png = encode_png(rgb, width, height)
        got_w, got_h, raw = parse_png(png)
        self.assertEqual((got_w, got_h), (width, height))
        # Each scanline starts with filter byte 0.
        rows = []
        stride = width * 3
        for y in range(height):
            start = y * (stride + 1)
            self.assertEqual(raw[start], 0)
            rows.append(raw[start + 1:start + 1 + stride])
        self.assertEqual(b"".join(rows), rgb)

    def test_short_input_rejected(self) -> None:
        with self.assertRaises(ValueError):
            encode_png(b"\x00" * 5, 2, 2)

    def test_crop_keeps_pixels(self) -> None:
        width, height = 4, 3
        rgb = bytearray()
        for y in range(height):
            for x in range(width):
                rgb.extend((x * 10, y * 10, 5))
        bitmap = Bitmap(width, height, bytes(rgb))
        crop = bitmap.crop(1, 1, 2, 2)
        self.assertEqual((crop.width, crop.height), (2, 2))
        self.assertEqual(crop.rgb, bytes([10, 10, 5, 20, 10, 5, 10, 20, 5, 20, 20, 5]))

    def test_thumbnail_dimensions(self) -> None:
        bitmap = Bitmap(400, 200, b"\x20\x30\x40" * (400 * 200))
        thumb = bitmap.thumbnail(100, 100)
        self.assertEqual((thumb.width, thumb.height), (100, 50))

    def test_colorref(self) -> None:
        self.assertEqual(winutil.colorref("#112233"), 0x00332211)
        self.assertEqual(winutil.colorref("112233"), 0x00332211)

    @unittest.skipUnless(sys.platform == "win32", "Windows-only capture")
    def test_grab_monitor(self) -> None:
        try:
            capture = winutil.monitor_for_cursor()
            from cursorask.capture import grab_monitor
            grabbed = grab_monitor(capture)
        except Exception as exc:  # locked sessions cannot capture
            self.skipTest(f"screen capture unavailable: {exc}")
        self.assertEqual(grabbed.bitmap.width, capture.bounds.width)
        self.assertEqual(grabbed.bitmap.height, capture.bounds.height)
        self.assertEqual(len(grabbed.bitmap.rgb), 3 * grabbed.bitmap.width * grabbed.bitmap.height)
        png = grabbed.bitmap.png(level=1)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(parse_png(png)[:2], (capture.bounds.width, capture.bounds.height))


if __name__ == "__main__":
    unittest.main()
