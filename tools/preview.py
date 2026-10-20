"""Render CursorAsk UI states to PNG for visual review.

Usage:
    python tools/preview.py [state ...]

States: empty, answer, web, error, settings, region, all
PNGs are written to artifacts/.
"""

from __future__ import annotations

import sys
import time
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cursorask import winutil

winutil.enable_dpi_awareness()

from cursorask.capture import Bitmap, Capture, grab_region
from cursorask.config import Config
from cursorask.providers import Provider
from cursorask.region import RegionSelector
from cursorask.settings import SettingsWindow
from cursorask.ui import Overlay, OverlayCallbacks

ARTIFACTS = ROOT / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)


# ---------------------------------------------------------------------------
# A synthetic desktop so previews contain no personal information
# ---------------------------------------------------------------------------

def _fill(bitmap: bytearray, width: int, x1: int, y1: int, x2: int, y2: int,
          color: tuple[int, int, int]) -> None:
    x1, x2 = max(0, min(x1, width)), max(0, min(x2, width))
    stride = width * 3
    row = bytes(color) * max(0, x2 - x1)
    for y in range(max(0, y1), max(0, y2)):
        start = y * stride + x1 * 3
        bitmap[start:start + len(row)] = row


def synthetic_screen(width: int, height: int) -> Bitmap:
    stride = width * 3
    data = bytearray(stride * height)
    for y in range(height):
        t = y / max(1, height - 1)
        color = (int(9 + 10 * t), int(14 + 12 * t), int(24 + 18 * t))
        data[y * stride:(y + 1) * stride] = bytes(color) * width
    # desktop "windows"
    _fill(data, width, 80, 60, width - 90, height - 90, (15, 19, 27))
    _fill(data, width, 80, 60, width - 90, 104, (21, 26, 36))
    _fill(data, width, 80, 104, 300, height - 90, (18, 22, 31))
    _fill(data, width, 300, 104, width - 90, height - 160, (13, 17, 24))
    _fill(data, width, 300, height - 160, width - 90, height - 90, (17, 21, 30))
    # traffic lights
    for i, color in enumerate(((255, 107, 107), (250, 190, 90), (86, 200, 130))):
        _fill(data, width, 100 + i * 20, 76, 112 + i * 20, 88, color)
    # toolbar and address bar
    _fill(data, width, 100, 116, 280, 134, (44, 52, 70))
    _fill(data, width, 460, 128, width - 130, 146, (36, 43, 58))
    # sidebar rows
    for i in range(8):
        y = 140 + i * 52
        _fill(data, width, 104, y, 276, y + 26, (28, 34, 47) if i == 1 else (23, 28, 39))
    # content: headings, cards, code block
    _fill(data, width, 340, 140, 720, 164, (58, 66, 86))
    _fill(data, width, 340, 182, 980, 194, (38, 45, 60))
    _fill(data, width, 340, 206, 900, 218, (38, 45, 60))
    _fill(data, width, 340, 250, width - 160, 420, (20, 25, 35))
    _fill(data, width, 340, 250, width - 160, 274, (27, 33, 45))
    for i in range(6):
        _fill(data, width, 360, 292 + i * 20, 360 + 280 + (i * 70), 300 + i * 20,
              (42, 50, 66))
    _fill(data, width, 340, 460, 760, 484, (66, 58, 110))
    _fill(data, width, 340, 502, 1000, 514, (38, 45, 60))
    _fill(data, width, 340, 526, 940, 538, (38, 45, 60))
    _fill(data, width, 340, 550, 1010, 562, (38, 45, 60))
    # accent orb
    for radius in range(46, 0, -1):
        ratio = 1 - radius / 46
        color = (int(80 + 90 * ratio), int(70 + 60 * ratio), int(200 + 40 * ratio))
        for dy in range(-radius, radius + 1):
            span = int((radius * radius - dy * dy) ** 0.5)
            y = 700 + dy
            if 0 <= y < height:
                _fill(data, width, 140 - span, y, 140 + span, y + 1, color)
    return Bitmap(width, height, bytes(data))


def fake_capture() -> Capture:
    monitor = winutil.monitor_for_cursor()
    width = max(800, monitor.bounds.width)
    height = max(600, monitor.bounds.height)
    bitmap = synthetic_screen(width, height)
    return Capture(bitmap=bitmap, monitor=monitor, source="screen")


def fake_provider(**overrides) -> Provider:
    values = dict(kind="gemini", name="Google Gemini", model="gemini-2.5-flash",
                  base_url="https://generativelanguage.googleapis.com/v1beta",
                  api_key="demo-key", supports_images=True, requires_key=True)
    values.update(overrides)
    return Provider(**values)


def shoot_widget(widget: tk.Misc, name: str) -> Path:
    widget.update_idletasks()
    widget.update()
    time.sleep(0.35)
    widget.update()
    try:
        hwnd = int(widget.wm_frame(), 16)
    except (tk.TclError, ValueError):
        hwnd = widget.winfo_id()
    rect = winutil.window_rect(hwnd)
    if rect is None:
        raise RuntimeError("Could not find the window rectangle")
    image = grab_region(rect).bitmap
    path = ARTIFACTS / f"ui-{name}.png"
    path.write_bytes(image.png(level=3))
    print(f"wrote {path} ({image.width}x{image.height})")
    return path


# ---------------------------------------------------------------------------
# States
# ---------------------------------------------------------------------------

SAMPLE_QUESTION = "Why does this checkout show VAT twice?"
SAMPLE_ANSWER = """\
**The VAT is being applied before the discount, not after.**

In the order summary the discount sits *below* the tax line, so the tax is
calculated on the pre-discount subtotal.

- Subtotal: €49.00
- Discount: −€10.00
- Tax shown: €9.31 (21% of **€49**)
- Expected tax: €8.19 (21% of **€39**)

**To fix it**, apply the discount to the line total before calculating tax, or
move the discount line above the tax row in the summary template.
"""


def make_overlay() -> Overlay:
    callbacks = OverlayCallbacks(
        on_submit=lambda *_: None,
        on_close=lambda: None,
        on_stop=lambda: None,
        on_new=lambda: None,
        on_region=lambda: None,
        on_capture=lambda: None,
        on_remove_capture=lambda: None,
        on_settings=lambda: None,
        on_voice=lambda: None,
        on_voice_stop=lambda: None,
        on_voice_cancel=lambda: None,
        on_speak=lambda: None,
    )
    overlay = Overlay(callbacks, hide_on_focus_loss=False)
    overlay.show_launcher(fake_provider(), fake_capture())
    mon = winutil.monitor_for_cursor()
    overlay._x = mon.work.left + 150
    overlay._y = mon.work.top + 120
    overlay.geometry(f"{overlay._width}x{overlay.winfo_height()}+{overlay._x}+{overlay._y}")
    return overlay


def preview_empty() -> None:
    overlay = make_overlay()
    overlay.entry.insert(0, "")
    overlay._sync_placeholder()
    overlay.after(500, lambda: (shoot_widget(overlay, "empty"), overlay.destroy_launcher()))
    overlay.mainloop()


def preview_answer() -> None:
    overlay = make_overlay()
    overlay.entry.insert(0, SAMPLE_QUESTION)
    overlay._sync_placeholder()
    overlay.begin_answer(SAMPLE_QUESTION, fake_provider())
    chunks = SAMPLE_ANSWER.split(" ")
    index = [0]

    def stream_more() -> None:
        if index[0] >= len(chunks):
            overlay.finish_answer(SAMPLE_ANSWER, 1.7)
            overlay.after(700, lambda: (shoot_widget(overlay, "answer"),
                                        overlay.destroy_launcher()))
            return
        overlay.append_stream(" ".join(chunks[index[0]:index[0] + 3]) + " ")
        index[0] += 3
        overlay.after(30, stream_more)

    overlay.after(100, stream_more)
    overlay.mainloop()


def preview_web() -> None:
    overlay = make_overlay()
    overlay.set_mode("web")
    overlay.entry.insert(0, "best window manager for windows 11")
    overlay._sync_placeholder()
    overlay.after(500, lambda: (shoot_widget(overlay, "web"),
                                overlay.destroy_launcher()))
    overlay.mainloop()


def preview_error() -> None:
    overlay = make_overlay()
    overlay.set_capture(None)
    overlay.entry.insert(0, "What does this error mean?")
    overlay._sync_placeholder()
    overlay.show_error(
        "The API key was rejected. Check it in Settings.\n\ninvalid api key: sk-…",
        retry=lambda: None)
    overlay.after(600, lambda: (shoot_widget(overlay, "error"),
                                overlay.destroy_launcher()))
    overlay.mainloop()


def preview_thinking() -> None:
    overlay = make_overlay()
    overlay.entry.insert(0, SAMPLE_QUESTION)
    overlay._sync_placeholder()
    overlay.begin_answer(SAMPLE_QUESTION, fake_provider())
    overlay.after(900, lambda: (shoot_widget(overlay, "thinking"),
                               overlay.destroy_launcher()))
    overlay.mainloop()


def preview_voice() -> None:
    overlay = make_overlay()
    overlay.set_voice_context(True)
    overlay.begin_voice()
    overlay.set_voice_level(0.65)
    overlay.after(1200, lambda: (shoot_widget(overlay, "voice"),
                                 overlay.destroy_launcher()))
    overlay.mainloop()


def preview_settings() -> None:
    root = tk.Tk()
    root.withdraw()
    cfg = Config({}, ARTIFACTS / "_preview_config.json")
    cfg.update({"provider": "gemini", "model": "gemini-2.5-flash",
                "api_key": "AIzaSyDemoKeyPlaceholder"})
    window = SettingsWindow(root, cfg, "ctrl+alt+space", "",
                            on_save=lambda values: (True, "Saved."),
                            on_quit=lambda: None)
    window.after(800, lambda: (shoot_widget(window, "settings"),
                               root.destroy()))
    root.mainloop()


def preview_region() -> None:
    root = tk.Tk()
    root.withdraw()
    capture = fake_capture()
    selector = RegionSelector(root, capture, lambda bitmap: None)

    def select() -> None:
        selector._update_selection(330, 250, 1180, 720)
        selector.after(500, lambda: (shoot_widget(selector, "region"),
                                     root.destroy()))

    selector.after(400, select)
    root.mainloop()


def preview_connect() -> None:
    overlay = make_overlay()
    disconnected = Provider(
        kind="", name="Not connected", model="", base_url="", api_key="",
        supports_images=False, requires_key=True,
        issue="Connect a model in Settings to ask questions.")
    overlay.set_provider(disconnected)
    overlay.show_connect_notice(disconnected)
    overlay.after(600, lambda: (shoot_widget(overlay, "connect"),
                                overlay.destroy_launcher()))
    overlay.mainloop()


STATES = {
    "empty": preview_empty,
    "answer": preview_answer,
    "thinking": preview_thinking,
    "voice": preview_voice,
    "web": preview_web,
    "error": preview_error,
    "connect": preview_connect,
    "settings": preview_settings,
    "region": preview_region,
}


def main() -> int:
    requested = sys.argv[1:] or ["all"]
    if "all" in requested:
        requested = list(STATES)
    for name in requested:
        action = STATES.get(name)
        if not action:
            print(f"unknown state: {name}")
            continue
        action()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
