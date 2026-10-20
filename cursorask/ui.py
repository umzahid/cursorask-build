"""Tkinter UI for CursorAsk: the launcher overlay and small shared widgets."""

from __future__ import annotations

import base64
import logging
import math
import re
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from dataclasses import dataclass
from typing import Callable

from . import winutil
from .capture import Capture
from .config import resource_path
from .providers import Provider

LOG = logging.getLogger("cursorask.ui")
ASSETS = resource_path("assets")

IS_MAC = sys.platform == "darwin"
UI_FAMILY = "Segoe UI" if sys.platform == "win32" else "Helvetica Neue"
BRAND_FAMILY = "Bahnschrift" if sys.platform == "win32" else "Avenir Next"
MONO_FAMILY = "Consolas" if sys.platform == "win32" else "Menlo"
SYMBOL_FAMILY = "Segoe UI Symbol" if sys.platform == "win32" else "Apple Symbols"


# ---------------------------------------------------------------------------
# Palette & fonts
# ---------------------------------------------------------------------------

class T:
    BG = "#05080D"
    BG_SOFT = "#080D14"
    PANEL = "#090F17"
    FIELD = "#0B141E"
    FIELD_HOVER = "#0F1E2B"
    BORDER = "#162B3A"
    BORDER_SOFT = "#0F1E2A"
    TEXT = "#E8F4FF"
    TEXT_SOFT = "#C0D4E6"
    MUTED = "#7E94AB"
    DIM = "#4E657B"
    FAINT = "#33495D"
    ACCENT = "#5FE7FF"
    ACCENT_HOVER = "#A9F6FF"
    ACCENT_DARK = "#0E4C5A"
    ACCENT2 = "#9A8CFF"
    MINT = "#63F5C9"
    MINT_HOVER = "#A9FFE2"
    ERROR = "#FF6F91"
    WARN = "#FFC46B"
    LINK = "#8FC7FF"
    ANSWER_BG = "#05090F"
    CODE = "#BEE6FF"
    SELECT = "#123B4A"
    ON_ACCENT = "#021016"


class Fonts:
    """Font instances must be created after Tk's root exists."""

    def __init__(self, root: tk.Misc):
        self.brand = tkfont.Font(root=root, family=BRAND_FAMILY, size=9,
                                 weight="bold")
        self.entry = tkfont.Font(root=root, family=UI_FAMILY, size=13)
        self.body = tkfont.Font(root=root, family=UI_FAMILY, size=9)
        self.body_bold = tkfont.Font(root=root, family=UI_FAMILY, size=9,
                                     weight="bold")
        self.label = tkfont.Font(root=root, family=UI_FAMILY, size=7)
        self.label_bold = tkfont.Font(root=root, family=UI_FAMILY, size=7,
                                      weight="bold")
        self.tiny = tkfont.Font(root=root, family=UI_FAMILY, size=6)
        self.answer = tkfont.Font(root=root, family=UI_FAMILY, size=10)
        self.answer_bold = tkfont.Font(root=root, family=UI_FAMILY, size=10,
                                       weight="bold")
        self.answer_italic = tkfont.Font(root=root, family=UI_FAMILY, size=10,
                                         slant="italic")
        self.h1 = tkfont.Font(root=root, family=UI_FAMILY, size=12,
                              weight="bold")
        self.h2 = tkfont.Font(root=root, family=UI_FAMILY, size=11,
                              weight="bold")
        self.code = tkfont.Font(root=root, family=MONO_FAMILY, size=8)
        self.icon = tkfont.Font(root=root, family=SYMBOL_FAMILY, size=11)
        self.toast_title = tkfont.Font(root=root, family=UI_FAMILY, size=9,
                                       weight="bold")
        self.toast_body = tkfont.Font(root=root, family=UI_FAMILY, size=8)
        self.voice_title = tkfont.Font(root=root, family=UI_FAMILY, size=15,
                                       weight="bold")
        self.micro = self.label
        self.micro_bold = self.label_bold


# ---------------------------------------------------------------------------
# Small widgets
# ---------------------------------------------------------------------------

def rounded_points(x1: float, y1: float, x2: float, y2: float,
                   radius: float) -> list[float]:
    radius = max(0.0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    points: list[float] = []
    for cx, cy, start in (
        (x2 - radius, y1 + radius, -90),
        (x2 - radius, y2 - radius, 0),
        (x1 + radius, y2 - radius, 90),
        (x1 + radius, y1 + radius, 180),
    ):
        for step in range(5):
            angle = math.radians(start + step * 22.5)
            points.extend([cx + radius * math.cos(angle),
                           cy + radius * math.sin(angle)])
    return points


def draw_round_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float,
                    radius: float, **kwargs) -> int:
    return canvas.create_polygon(
        rounded_points(x1, y1, x2, y2, radius), smooth=True, splinesteps=24, **kwargs)


def _mix_color(first: str, second: str, ratio: float) -> str:
    ratio = max(0.0, min(1.0, ratio))
    a = first.lstrip("#")
    b = second.lstrip("#")
    channels = []
    for index in (0, 2, 4):
        left = int(a[index:index + 2], 16)
        right = int(b[index:index + 2], 16)
        channels.append(round(left + (right - left) * ratio))
    return "#{:02x}{:02x}{:02x}".format(*channels)


class GradientBar(tk.Canvas):
    """A hairline neon gradient used as the HUD accent."""

    def __init__(self, master: tk.Misc, *, start: str = T.ACCENT,
                 end: str = T.ACCENT2, height: int = 2, bg: str = T.BG):
        super().__init__(master, height=height, bg=bg, bd=0,
                         highlightthickness=0)
        self._start = start
        self._end = end
        self._height = height
        self.bind("<Configure>", lambda _e: self.redraw())

    def set_colors(self, start: str, end: str) -> None:
        self._start, self._end = start, end
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        width = max(2, self.winfo_width())
        steps = max(12, min(96, width // 6))
        for index in range(steps):
            x1 = int(index * width / steps)
            x2 = int((index + 1) * width / steps) + 1
            color = _mix_color(self._start, self._end, index / max(1, steps - 1))
            self.create_rectangle(x1, 0, x2, self._height, fill=color, outline="")


class PillButton(tk.Canvas):
    """A small canvas button with a rounded background and hover feedback."""

    def __init__(self, master: tk.Misc, text: str, command: Callable[[], None] | None,
                 *, width: int, height: int, bg: str, fg: str, fill: str = "",
                 hover_fill: str = "", hover_fg: str = "", border: str = "",
                 font: tkfont.Font | None = None, radius: int | None = None):
        super().__init__(master, width=width, height=height, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._command = command
        self._enabled = True
        self._base_fill = fill or bg
        self._hover_fill = hover_fill or self._base_fill
        self._base_fg = fg
        self._hover_fg = hover_fg or fg
        self._border = border
        self._shape = draw_round_rect(
            self, 0.5, 0.5, width - 0.5, height - 0.5,
            radius if radius is not None else height / 2,
            fill=self._base_fill, outline=border or "", width=1)
        self._label = self.create_text(
            width / 2, height / 2 + 1, text=text, fill=fg,
            font=font or ("Segoe UI", 9))
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._pressed = False

    def _on_enter(self, _event=None):
        if not self._enabled:
            return
        self.itemconfigure(self._shape, fill=self._hover_fill)
        self.itemconfigure(self._label, fill=self._hover_fg)

    def _on_leave(self, _event=None):
        self._pressed = False
        if not self._enabled:
            return
        self.itemconfigure(self._shape, fill=self._base_fill)
        self.itemconfigure(self._label, fill=self._base_fg)

    def _on_press(self, _event=None):
        self._pressed = self._enabled

    def _on_release(self, _event=None):
        if not (self._enabled and self._pressed):
            return
        self._pressed = False
        if self._command:
            self._command()

    def set_text(self, text: str) -> None:
        self.itemconfigure(self._label, text=text)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.configure(cursor="hand2" if enabled else "")
        self.itemconfigure(self._label,
                           fill=self._base_fg if enabled else T.DIM)

    def set_style(self, *, fill: str | None = None, fg: str | None = None,
                  hover_fill: str | None = None, border: str | None = None) -> None:
        if fill is not None:
            self._base_fill = fill
            self._hover_fill = hover_fill if hover_fill is not None else fill
        if fg is not None:
            self._base_fg = fg
            self._hover_fg = fg
        if border is not None:
            self._border = border
            self.itemconfigure(self._shape, outline=border)
        self.itemconfigure(self._shape, fill=self._base_fill)
        self.itemconfigure(self._label, fill=self._base_fg)


class Toggle(tk.Canvas):
    """A compact on/off switch."""

    def __init__(self, master: tk.Misc, value: bool, on_change: Callable[[bool], None],
                 *, bg: str, width: int = 40, height: int = 22):
        super().__init__(master, width=width, height=height, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._value = bool(value)
        self._on_change = on_change
        self._toggle_w, self._toggle_h = width, height
        self._track = draw_round_rect(self, 1, 1, width - 1, height - 1,
                                      (height - 2) / 2, fill=T.BORDER, outline="")
        self._knob = self.create_oval(0, 0, 0, 0, fill="#F4F6FA", outline="")
        self._draw()
        self.bind("<Button-1>", self._toggle)

    def _draw(self) -> None:
        size = self._toggle_h - 8
        y1 = 4
        if self._value:
            self.itemconfigure(self._track, fill=T.ACCENT_DARK)
            x1 = self._toggle_w - size - 4
        else:
            self.itemconfigure(self._track, fill=T.BORDER)
            x1 = 4
        self.coords(self._knob, x1, y1, x1 + size, y1 + size)

    def _toggle(self, _event=None):
        self._value = not self._value
        self._draw()
        self._on_change(self._value)

    @property
    def value(self) -> bool:
        return self._value

    def set(self, value: bool) -> None:
        self._value = bool(value)
        self._draw()


class AssistantAvatar(tk.Canvas):
    """Small glowing assistant orb used as the product mark."""

    def __init__(self, master: tk.Misc, *, bg: str, size: int = 28):
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0)
        cx = cy = size / 2
        self.create_oval(1, 1, size - 1, size - 1,
                         fill="#06141E", outline=T.ACCENT_DARK)
        self.create_arc(3, 3, size - 3, size - 3, start=28, extent=232,
                        style="arc", outline=T.ACCENT, width=1)
        self.create_arc(6, 6, size - 6, size - 6, start=214, extent=168,
                        style="arc", outline=T.ACCENT2, width=1)
        self.create_oval(cx - 5, cy - 5, cx + 5, cy + 5,
                         fill=T.ACCENT_DARK, outline=T.ACCENT)
        self.create_oval(cx - 3, cy - 3, cx + 3, cy + 3,
                         fill=T.ACCENT, outline="")
        self.create_oval(cx - 1, cy - 2, cx + 1, cy,
                         fill="#E8FFFF", outline="")
        self.create_oval(size - 7, 2, size - 3, 6,
                         fill=T.MINT, outline="")


class InputShell(tk.Canvas):
    """Rounded composer chrome drawn behind a real Tk Entry."""

    def __init__(self, master: tk.Misc, *, height: int = 48, bg: str = T.BG):
        super().__init__(master, height=height, bg=bg, bd=0,
                         highlightthickness=0)
        self._focused = False
        self.bind("<Configure>", lambda _e: self.redraw())
        self.after_idle(self.redraw)

    def set_focused(self, focused: bool) -> None:
        if focused == self._focused:
            return
        self._focused = focused
        self.redraw()

    def redraw(self) -> None:
        self.delete("chrome")
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        draw_round_rect(
            self, 1, 1, width - 1, height - 1, 13,
            fill=T.FIELD,
            outline=T.ACCENT if self._focused else T.BORDER,
            width=1, tags="chrome")
        draw_round_rect(
            self, 4, 4, width - 4, height - 4, 10,
            outline=T.ACCENT_DARK if self._focused else T.BORDER_SOFT,
            width=1, tags="chrome")


class SendOrb(tk.Canvas):
    """Circular submit/stop button embedded in the composer."""

    def __init__(self, master: tk.Misc, command: Callable[[], None], *,
                 bg: str, size: int = 32):
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._command = command
        self._size = size
        self._enabled = True
        self._hover = False
        self._fill = T.ACCENT
        self._hover_fill = T.ACCENT_HOVER
        self._fg = T.ON_ACCENT
        self._glyph = "↑"
        self._draw()
        self.bind("<Button-1>", self._on_release)
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))

    def _draw(self) -> None:
        self.delete("all")
        size = self._size
        if not self._enabled:
            fill, fg, outline = T.FIELD, T.DIM, T.BORDER_SOFT
        else:
            fill = self._hover_fill if self._hover else self._fill
            fg, outline = self._fg, fill
        self.create_oval(1, 1, size - 1, size - 1,
                         fill=fill, outline=outline)
        self.create_oval(5, 5, size - 5, size - 5,
                         outline=_mix_color(fill, "#FFFFFF", 0.35), width=1)
        self.create_text(size / 2, size / 2 - 1, text=self._glyph,
                         fill=fg, font=("Segoe UI Symbol", 13, "bold"))

    def _set_hover(self, active: bool) -> None:
        if not self._enabled:
            return
        self._hover = active
        self._draw()

    def _on_release(self, _event=None) -> None:
        if self._enabled and self._command:
            self._command()

    def set_text(self, text: str) -> None:
        upper = text.upper()
        if upper == "WAIT":
            self._glyph = "…"
        elif upper in ("SEARCH", "WEB"):
            self._glyph = "↗"
        else:
            self._glyph = "↑"
        self._draw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.configure(cursor="hand2" if enabled else "")
        self._draw()

    def set_style(self, *, fill: str | None = None, fg: str | None = None,
                  hover_fill: str | None = None, **_ignored) -> None:
        if fill is not None:
            self._fill = fill
            self._hover_fill = hover_fill if hover_fill is not None else fill
        if fg is not None:
            self._fg = fg
        self._draw()


class MicOrb(tk.Canvas):
    """Small microphone orb used in the composer."""

    def __init__(self, master: tk.Misc, command: Callable[[], None], *,
                 bg: str, size: int = 28):
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._command = command
        self._size = size
        self._shape = draw_round_rect(self, 1, 1, size - 1, size - 1,
                                      size / 2, fill=T.FIELD, outline=T.BORDER)
        cx = size / 2
        draw_round_rect(self, cx - 3.5, 7, cx + 3.5, 17, 3.5,
                        fill=T.ACCENT, outline="")
        self.create_arc(cx - 7, 10, cx + 7, 22, start=200, extent=140,
                        style="arc", outline=T.ACCENT, width=2)
        self.create_line(cx, 21, cx, 24, fill=T.ACCENT, width=2)
        self.create_line(cx - 4, 24, cx + 4, 24, fill=T.ACCENT, width=2)
        self.bind("<Button-1>", lambda _e: self._command())
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))

    def _hover(self, active: bool) -> None:
        self.itemconfigure(self._shape, outline=T.ACCENT if active else T.BORDER,
                           fill=T.FIELD_HOVER if active else T.FIELD)


class VoiceOrb(tk.Canvas):
    """Glowing voice orb with a pulsing ring and a microphone glyph."""

    def __init__(self, master: tk.Misc, *, bg: str, size: int = 88):
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0)
        self._size = size
        self._level = 0.0
        self._phase = 0.0
        self._state = "listening"
        self._job: str | None = None
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._tick()

    def stop(self) -> None:
        self._running = False
        if self._job:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level)))

    def set_state(self, state: str) -> None:
        self._state = state
        self._draw()

    def _tick(self) -> None:
        self._job = None
        if not self._running:
            return
        self._phase += 0.17
        self._draw()
        try:
            self._job = self.after(55, self._tick)
        except tk.TclError:
            pass

    def _draw(self) -> None:
        self.delete("all")
        size = self._size
        cx = cy = size / 2
        if self._state == "error":
            first, second = T.ERROR, T.WARN
        elif self._state == "transcribing":
            first, second = T.ACCENT2, T.LINK
        else:
            first, second = T.ACCENT, T.ACCENT2
        pulse = math.sin(self._phase) * 2.2 + self._level * 4.0
        for index, radius in enumerate((36, 31, 26)):
            ratio = 0.78 - index * 0.12
            fill = _mix_color(second if index % 2 else first, T.FIELD, ratio)
            outline = _mix_color(first, T.BG, 0.35 + index * 0.15)
            self.create_oval(cx - radius - pulse, cy - radius - pulse,
                             cx + radius + pulse, cy + radius + pulse,
                             fill=fill, outline=outline, width=1)
        core = 20
        self.create_oval(cx - core, cy - core, cx + core, cy + core,
                         fill=_mix_color(first, T.FIELD, 0.18),
                         outline=T.ACCENT_HOVER, width=1)
        # Compact microphone glyph.
        draw_round_rect(self, cx - 4, cy - 13, cx + 4, cy + 2, 4,
                        fill=T.ON_ACCENT, outline="")
        self.create_arc(cx - 8, cy - 9, cx + 8, cy + 6, start=200, extent=140,
                        style="arc", outline=T.ON_ACCENT, width=2)
        self.create_line(cx, cy + 5, cx, cy + 9, fill=T.ON_ACCENT, width=2)
        self.create_line(cx - 4, cy + 9, cx + 4, cy + 9,
                         fill=T.ON_ACCENT, width=2)


class Waveform(tk.Canvas):
    """Animated voice waveform bars."""

    def __init__(self, master: tk.Misc, *, bg: str, height: int = 36,
                 bars: int = 30):
        super().__init__(master, height=height, bg=bg, bd=0,
                         highlightthickness=0)
        self._height = height
        self._bars_count = bars
        self._bars: list[int] = []
        self._phase = 0.0
        self._level = 0.0
        self._state = "listening"
        self._job: str | None = None
        self._running = False
        self.bind("<Configure>", lambda _e: self._rebuild())

    def _rebuild(self) -> None:
        self.delete("all")
        self._bars = []
        width = max(80, self.winfo_width())
        count = max(12, min(self._bars_count, width // 7))
        gap = width / count
        for index in range(count):
            x = gap * (index + 0.5)
            item = self.create_line(x, self._height / 2, x, self._height / 2,
                                    width=2, capstyle=tk.ROUND,
                                    fill=_mix_color(T.ACCENT, T.ACCENT2,
                                                    index / max(1, count - 1)))
            self._bars.append(item)

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        if not self._bars:
            self._rebuild()
        self._tick()

    def stop(self) -> None:
        self._running = False
        if self._job:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level)))

    def set_state(self, state: str) -> None:
        self._state = state

    def _tick(self) -> None:
        self._job = None
        if not self._running:
            return
        self._phase += 0.2
        for index, item in enumerate(self._bars):
            if self._state == "transcribing":
                amplitude = 0.10 + 0.10 * abs(math.sin(self._phase + index * 0.5))
            else:
                wave = abs(math.sin(self._phase * 1.4 + index * 0.56))
                amplitude = (0.18 + wave * (0.35 + self._level * 0.9))
            half = max(1.5, self._height * 0.42 * amplitude)
            x = self.coords(item)[0]
            self.coords(item, x, self._height / 2 - half,
                        x, self._height / 2 + half)
        try:
            self._job = self.after(55, self._tick)
        except tk.TclError:
            pass


class VoiceStage(tk.Frame):
    """Dribbble-style listening card with an orb, copy and waveform."""

    def __init__(self, master: tk.Misc, *, on_stop: Callable[[], None],
                 on_cancel: Callable[[], None], fonts: Fonts):
        super().__init__(master, bg=T.BG)
        self._fonts = fonts
        self._on_stop = on_stop
        self._on_cancel = on_cancel
        self._screen = True
        self.card = tk.Frame(self, bg=T.FIELD, highlightthickness=1,
                             highlightbackground=T.ACCENT_DARK)
        self.card.pack(fill="x")
        top = tk.Frame(self.card, bg=T.FIELD)
        top.pack(fill="x", padx=14, pady=(12, 0))
        self.orb = VoiceOrb(top, bg=T.FIELD, size=84)
        self.orb.pack(side="left", padx=(2, 14))
        texts = tk.Frame(top, bg=T.FIELD)
        texts.pack(side="left", fill="x", expand=True)
        tk.Label(texts, text="VOICE AGENT", bg=T.FIELD, fg=T.ACCENT2,
                 font=fonts.label_bold).pack(anchor="w")
        self.title = tk.Label(texts, text="Listening", bg=T.FIELD, fg=T.TEXT,
                              font=fonts.voice_title)
        self.title.pack(anchor="w", pady=(2, 0))
        self.subtitle = tk.Label(
            texts, text="Speak naturally — your screen is attached.",
            bg=T.FIELD, fg=T.MUTED, font=fonts.body, justify="left",
            wraplength=330)
        self.subtitle.pack(anchor="w", pady=(2, 0))
        self.waveform = Waveform(self.card, bg=T.FIELD, height=32)
        self.waveform.pack(fill="x", padx=16, pady=(8, 0))
        bottom = tk.Frame(self.card, bg=T.FIELD)
        bottom.pack(fill="x", padx=14, pady=(5, 10))
        tk.Label(bottom, text="ESC CANCEL   ·   ENTER STOP", bg=T.FIELD,
                 fg=T.DIM, font=fonts.label_bold).pack(side="left")
        self.stop_button = PillButton(
            bottom, "STOP", on_stop, width=64, height=24, bg=T.FIELD,
            fg=T.ON_ACCENT, fill=T.ACCENT, hover_fill=T.ACCENT_HOVER,
            font=fonts.label_bold)
        self.stop_button.pack(side="right")

    def start(self, has_screen: bool = True) -> None:
        self._screen = has_screen
        self.set_state("listening")
        self.orb.start()
        self.waveform.start()

    def stop(self) -> None:
        self.orb.stop()
        self.waveform.stop()

    def set_level(self, level: float) -> None:
        self.orb.set_level(level)
        self.waveform.set_level(level)

    def set_state(self, state: str, detail: str = "") -> None:
        self.orb.set_state(state)
        self.waveform.set_state(state)
        if state == "transcribing":
            self.title.configure(text="Transcribing")
            self.subtitle.configure(
                text="Turning your voice into a question…", fg=T.MUTED)
            self.stop_button.set_enabled(False)
        elif state == "error":
            self.title.configure(text="Voice unavailable", fg=T.ERROR)
            self.subtitle.configure(text=detail or "Try again in a moment.",
                                    fg=T.MUTED)
            self.stop_button.set_text("CLOSE")
            self.stop_button.set_enabled(True)
        else:
            self.title.configure(text="Listening", fg=T.TEXT)
            self.subtitle.configure(
                text=("Speak naturally — your screen is attached."
                      if self._screen else
                      "Speak naturally — no screen context this time."),
                fg=T.MUTED)
            self.stop_button.set_text("STOP")
            self.stop_button.set_enabled(True)


class ScrollIndicator(tk.Canvas):
    """A slim, dark scrollbar that matches the answer panel."""

    def __init__(self, master: tk.Misc, text: tk.Text, *, bg: str, width: int = 12):
        super().__init__(master, width=width, height=1, bg=bg,
                         highlightthickness=0, bd=0, cursor="arrow")
        self._text = text
        self._bar_width = width
        self._first, self._last = 0.0, 1.0
        self._thumb = self.create_polygon(
            rounded_points(4, 0, width - 4, 0, 0), smooth=True,
            fill="#1E3F4C", outline="", state="hidden")
        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Button-1>", self._jump)
        self.bind("<B1-Motion>", self._jump)
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<Enter>", lambda _e: self.itemconfigure(self._thumb, fill="#2D5E70"))
        self.bind("<Leave>", lambda _e: self.itemconfigure(self._thumb, fill="#1E3F4C"))

    def set(self, first: str, last: str) -> None:
        try:
            self._first, self._last = float(first), float(last)
        except (TypeError, ValueError):
            return
        self._redraw()

    def _redraw(self) -> None:
        height = self.winfo_height()
        if height <= 1:
            return
        if self._last - self._first >= 0.96:
            self.itemconfigure(self._thumb, state="hidden")
            return
        self.itemconfigure(self._thumb, state="normal")
        top = int(self._first * height) + 2
        bottom = int(self._last * height) - 2
        bottom = max(bottom, top + 22)
        bottom = min(bottom, height - 2)
        self.coords(self._thumb,
                    *rounded_points(4, top, self._bar_width - 4, bottom, 2))

    def _jump(self, event) -> None:
        height = max(1, self.winfo_height())
        span = max(0.02, self._last - self._first)
        fraction = max(0.0, min(1.0, event.y / height - span / 2))
        self._text.yview_moveto(fraction)
        return "break"

    def _wheel(self, event) -> str:
        self._text.yview_scroll(int(-event.delta / 120), "units")
        return "break"


def make_keycap(parent: tk.Misc, label: str, *, bg: str) -> tk.Label:
    return tk.Label(parent, text=label, bg=T.FIELD, fg=T.MUTED,
                    font=("Segoe UI", 7, "bold"), padx=4, pady=0,
                    bd=0, highlightthickness=1,
                    highlightbackground=T.BORDER_SOFT)


def make_hint(parent: tk.Misc, text: str, *, bg: str) -> tk.Label:
    return tk.Label(parent, text=text, bg=bg, fg=T.DIM,
                    font=("Segoe UI", 7), bd=0)


def truncate(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------------------------------------------------------------------------
# Overlay callbacks
# ---------------------------------------------------------------------------

@dataclass
class OverlayCallbacks:
    on_submit: Callable[[str, str], None]
    on_close: Callable[[], None]
    on_stop: Callable[[], None]
    on_new: Callable[[], None]
    on_region: Callable[[], None]
    on_capture: Callable[[], None]
    on_remove_capture: Callable[[], None]
    on_settings: Callable[[], None]
    on_voice: Callable[[], None]
    on_voice_stop: Callable[[], None]
    on_voice_cancel: Callable[[], None]
    on_speak: Callable[[], None]


# ---------------------------------------------------------------------------
# Main launcher window
# ---------------------------------------------------------------------------

class Overlay(tk.Tk):
    BASE_WIDTH = 500  # logical px; scaled for the current DPI

    def __init__(self, callbacks: OverlayCallbacks,
                 hotkey_text: str = "Ctrl + Alt + Space",
                 voice_hotkey_text: str = "Ctrl + Alt + V",
                 hide_on_focus_loss: bool = True):
        super().__init__()
        self.callbacks = callbacks
        self._hotkey_text = hotkey_text
        self._voice_hotkey_text = voice_hotkey_text
        self._hide_on_focus_loss = hide_on_focus_loss
        self.title("CursorAsk")
        self.withdraw()
        # macOS keeps a native title bar: Tk's borderless windows can be
        # unreliable about becoming the key window, and typing must always work.
        self._borderless = not IS_MAC
        if self._borderless:
            self.overrideredirect(True)
        else:
            self._configure_mac_appearance()
        self.attributes("-topmost", True)
        self.configure(bg=T.BORDER)
        self._icon_photo: tk.PhotoImage | None = None
        try:
            self._icon_photo = tk.PhotoImage(file=str(ASSETS / "cursorask.png"))
            self.iconphoto(True, self._icon_photo)
        except (tk.TclError, OSError):
            self._icon_photo = None
        try:
            self.tk.call("tk", "scaling", self.tk.call("tk", "scaling"))
        except tk.TclError:
            pass

        self.fonts = Fonts(self)
        # Tk geometry is in points on macOS and in physical pixels on Windows.
        if sys.platform == "win32":
            self._scale = max(1.0, float(self.winfo_fpixels("1i")) / 96.0)
        else:
            self._scale = 1.0
        self._width = int(self.BASE_WIDTH * self._scale)
        self._visible = False
        self._busy = False
        self._mode = "ask"
        self._capture: Capture | None = None
        self._provider: Provider | None = None
        self._answer_md = ""
        self._stream_seen = False
        self._last_query = ""
        self._history: list[str] = []
        self._history_index = 0
        self._x = 100
        self._y = 100
        self._monitor = winutil.monitor_for_cursor()
        self._aux_windows: set[int] = set()
        self._shown_at = 0.0
        self._focus_job: str | None = None
        self._focus_acquired = False
        self._thinking_job: str | None = None
        self._thinking_step = 0
        self._thumb_photo: tk.PhotoImage | None = None
        self._drag_offset: tuple[int, int] | None = None
        self._notice_buttons: list[tk.Widget] = []
        self._voice_active = False
        self._build()

        self.bind("<Escape>", self._on_escape)
        self.bind("<Return>", self._on_voice_return)
        self.bind("<Control-comma>", lambda _e: self.callbacks.on_settings())
        self.protocol("WM_DELETE_WINDOW", self.callbacks.on_close)

    # -- construction ------------------------------------------------------

    def _configure_mac_appearance(self) -> None:
        try:
            from AppKit import NSApplication, NSAppearance
            NSApplication.sharedApplication().setAppearance_(
                NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"))
        except Exception:
            LOG.debug("Could not apply the dark macOS appearance", exc_info=True)

    def _build(self) -> None:
        outer = tk.Frame(self, bg=T.BORDER)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        self.inner = tk.Frame(outer, bg=T.BG)
        self.inner.pack(fill="both", expand=True)
        self._outer = outer

        self.top_glow = GradientBar(self.inner, bg=T.BG, height=2)
        self.top_glow.pack(fill="x")

        self._build_header()

        # Voice stage (hidden until the microphone is active) -----------------
        self.voice_panel = tk.Frame(self.inner, bg=T.BG)
        self.voice_stage = VoiceStage(
            self.voice_panel,
            on_stop=self.callbacks.on_voice_stop,
            on_cancel=self.callbacks.on_voice_cancel,
            fonts=self.fonts)
        self.voice_stage.pack(fill="x")

        # Input field ------------------------------------------------------
        self.entry_wrap = InputShell(self.inner, height=48, bg=T.BG)
        self.entry_wrap.pack(fill="x", padx=14, pady=(8, 0))
        entry_line = max(22, int(self.fonts.entry.metrics("linespace")))
        entry_y = max(4, (48 - entry_line) // 2 - 1)
        self.prompt_mark = tk.Label(
            self.entry_wrap, text="❯", bg=T.FIELD, fg=T.ACCENT,
            font=("Segoe UI Symbol", 11), bd=0)
        self.prompt_mark.place(x=15, rely=0.5, anchor="w")
        self.entry = tk.Entry(
            self.entry_wrap, bg=T.FIELD, fg=T.TEXT, insertbackground=T.ACCENT,
            relief="flat", bd=0, highlightthickness=0,
            font=self.fonts.entry, selectbackground=T.SELECT,
            selectforeground="#FFFFFF")
        self.entry.place(x=36, y=entry_y, relwidth=1.0, width=-152,
                         height=entry_line + 4)
        self.placeholder = tk.Label(
            self.entry_wrap, text="Ask your screen…",
            bg=T.FIELD, fg=T.FAINT, font=self.fonts.entry, cursor="xterm")
        self.placeholder.place(x=36, rely=0.5, anchor="w")
        self.placeholder.bind("<Button-1>", lambda _e: self.entry.focus_set())
        self.entry.bind("<KeyRelease>", self._sync_placeholder, add="+")
        self.entry.bind("<FocusIn>", self._entry_focus_in, add="+")
        self.entry.bind("<FocusOut>", self._entry_focus_out, add="+")
        self.entry.bind("<Return>", self._submit_event)
        self.entry.bind("<Tab>", self._toggle_mode_event)
        self.entry.bind("<ISO_Left_Tab>", self._toggle_mode_event)
        self.entry.bind("<Up>", self._history_up)
        self.entry.bind("<Down>", self._history_down)
        self.entry.bind("<Control-l>", self._clear_entry)
        self.entry_wrap.bind("<Button-1>", lambda _e: self.entry.focus_set())

        self.field_cover = tk.Frame(
            self.entry_wrap, bg=T.FIELD, bd=0, highlightthickness=0)
        self.field_cover.place(relx=1.0, x=-136, rely=0.5, anchor="w",
                               width=136, height=42)
        self.field_cover.bind("<Button-1>",
                              lambda _e: self.entry.focus_set())

        self.voice_button = MicOrb(
            self.entry_wrap, self.callbacks.on_voice, bg=T.FIELD, size=28)
        self.voice_button.place(relx=1.0, x=-54, rely=0.5, anchor="center")
        self.primary = SendOrb(
            self.entry_wrap, self._submit_clicked, bg=T.FIELD, size=32)
        self.primary.place(relx=1.0, x=-21, rely=0.5, anchor="center")

        # Context (screenshot) dock ---------------------------------------
        self.context_row = tk.Frame(
            self.inner, bg=T.PANEL, highlightthickness=1,
            highlightbackground=T.BORDER_SOFT)
        self.context_row.pack(fill="x", padx=14, pady=(6, 0))
        self.ctx_accent = tk.Frame(self.context_row, bg=T.ACCENT, width=2)
        self.ctx_accent.pack(side="left", fill="y")
        self.ctx_left = tk.Frame(self.context_row, bg=T.PANEL)
        self.ctx_left.pack(side="left", fill="x", expand=True,
                           padx=(9, 0), pady=3)
        self.ctx_actions = tk.Frame(self.context_row, bg=T.PANEL)
        self.ctx_actions.pack(side="right", padx=(0, 8))

        # Answer ------------------------------------------------------------
        self.answer_wrap = tk.Frame(self.inner, bg=T.BG)
        self.answer_divider = GradientBar(
            self.answer_wrap, bg=T.BG, height=1,
            start=T.ACCENT_DARK, end="#2A2250")
        self.answer_divider.pack(fill="x", pady=(8, 0))
        self.answer_panel = tk.Frame(self.answer_wrap, bg=T.BG)
        self.answer_panel.pack(fill="both", expand=True)
        self._build_answer_panel()
        self._answer_visible = False

        # Footer -------------------------------------------------------------
        self.footer = tk.Frame(self.inner, bg=T.BG)
        self.footer.pack(fill="x", padx=14, pady=(7, 0))
        self.hints = tk.Frame(self.footer, bg=T.BG)
        self.hints.pack(side="left")
        self._build_hints()
        self.footer_status = tk.Frame(self.footer, bg=T.BG)
        self.footer_status.pack(side="right")
        self.footer_dot = tk.Label(
            self.footer_status, text="●", bg=T.BG, fg=T.ACCENT,
            font=self.fonts.tiny)
        self.footer_dot.pack(side="left", padx=(0, 4))
        self.footer_hint = tk.Label(
            self.footer_status,
            text=f"VOICE  {self._voice_hotkey_text.upper()}",
            bg=T.BG, fg=T.DIM, font=self.fonts.tiny)
        self.footer_hint.pack(side="left")
        self.bottom_space = tk.Frame(self.inner, bg=T.BG, height=9)
        self.bottom_space.pack(fill="x")

        self._set_context(None)

    def _build_header(self) -> None:
        self.header = tk.Frame(self.inner, bg=T.BG)
        self.header.pack(fill="x", padx=14, pady=(7, 0))
        self.header.bind("<ButtonPress-1>", self._start_drag)
        self.header.bind("<B1-Motion>", self._on_drag)

        brand = tk.Frame(self.header, bg=T.BG)
        brand.pack(side="left")
        brand.bind("<ButtonPress-1>", self._start_drag)
        brand.bind("<B1-Motion>", self._on_drag)

        self.avatar = AssistantAvatar(brand, bg=T.BG, size=28)
        self.avatar.pack(side="left", padx=(0, 8))

        self.brand_text = tk.Frame(brand, bg=T.BG)
        self.brand_text.pack(side="left")
        self.brand_text.bind("<ButtonPress-1>", self._start_drag)
        self.brand_text.bind("<B1-Motion>", self._on_drag)

        top_line = tk.Frame(self.brand_text, bg=T.BG)
        top_line.pack(anchor="w")
        top_line.bind("<ButtonPress-1>", self._start_drag)
        top_line.bind("<B1-Motion>", self._on_drag)
        self.brand_label = tk.Label(
            top_line, text="CURSOR", bg=T.BG, fg=T.TEXT,
            font=self.fonts.brand)
        self.brand_label.pack(side="left")
        self.brand_slash = tk.Label(
            top_line, text="//", bg=T.BG, fg=T.ACCENT2,
            font=self.fonts.brand)
        self.brand_slash.pack(side="left", padx=(4, 3))
        self.brand_suffix = tk.Label(
            top_line, text="OS", bg=T.BG, fg=T.ACCENT,
            font=self.fonts.brand)
        self.brand_suffix.pack(side="left")
        self.brand_sub = tk.Label(
            self.brand_text, text="SCREEN INTELLIGENCE", bg=T.BG, fg=T.DIM,
            font=self.fonts.tiny)
        self.brand_sub.pack(anchor="w", pady=(1, 0))
        for widget in (self.brand_label, self.brand_slash, self.brand_suffix,
                       self.brand_sub, self.avatar):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)

        self.model_chip = tk.Frame(
            self.header, bg=T.PANEL, highlightthickness=1,
            highlightbackground=T.BORDER_SOFT)
        self.model_chip.pack(side="left", padx=(10, 0), pady=5)
        self.status_dot = tk.Canvas(self.model_chip, width=6, height=6,
                                    bg=T.PANEL, highlightthickness=0, bd=0)
        self.status_dot.pack(side="left", padx=(6, 4))
        self._dot_ring = self.status_dot.create_oval(
            0, 0, 5, 5, fill=T.BORDER_SOFT, outline="")
        self._dot_core = self.status_dot.create_oval(
            2, 2, 4, 4, fill=T.DIM, outline="")
        self.provider_label = tk.Label(
            self.model_chip, text="NO MODEL", bg=T.PANEL, fg=T.DIM,
            font=self.fonts.tiny, cursor="hand2")
        self.provider_label.pack(side="left", padx=(0, 7))
        self.provider_label.bind("<Button-1>",
                                 lambda _e: self.callbacks.on_settings())
        self.model_chip.bind("<Button-1>",
                             lambda _e: self.callbacks.on_settings())

        self.settings_btn = tk.Label(
            self.header, text="⚙", bg=T.BG, fg=T.DIM,
            font=("Segoe UI Symbol", 10), cursor="hand2", padx=4)
        self.settings_btn.pack(side="right")
        self.settings_btn.bind("<Button-1>", lambda _e: self.callbacks.on_settings())
        self.settings_btn.bind("<Enter>", lambda _e: self.settings_btn.configure(fg=T.ACCENT))
        self.settings_btn.bind("<Leave>", lambda _e: self.settings_btn.configure(fg=T.DIM))

        self.close_btn = tk.Label(
            self.header, text="×", bg=T.BG, fg=T.DIM,
            font=("Segoe UI", 11), cursor="hand2", padx=4)
        self.close_btn.pack(side="right", padx=(0, 2))
        self.close_btn.bind("<Button-1>", lambda _e: self.callbacks.on_close())
        self.close_btn.bind("<Enter>", lambda _e: self.close_btn.configure(fg=T.ERROR))
        self.close_btn.bind("<Leave>", lambda _e: self.close_btn.configure(fg=T.DIM))

        self.mode_switch = tk.Frame(
            self.header, bg=T.PANEL, highlightthickness=1,
            highlightbackground=T.BORDER_SOFT)
        self.mode_switch.pack(side="right", padx=(0, 10), pady=5)
        self.ask_tab = PillButton(
            self.mode_switch, "ASK", lambda: self.set_mode("ask", notify=True),
            width=36, height=20, bg=T.PANEL, fg=T.ACCENT, fill=T.ACCENT_DARK,
            hover_fill=T.FIELD, font=self.fonts.tiny)
        self.ask_tab.pack(side="left", padx=2, pady=2)
        self.web_tab = PillButton(
            self.mode_switch, "WEB", lambda: self.set_mode("web", notify=True),
            width=36, height=20, bg=T.PANEL, fg=T.DIM, fill=T.PANEL,
            hover_fill=T.FIELD, font=self.fonts.tiny)
        self.web_tab.pack(side="left", padx=(0, 2), pady=2)

    def _update_status_dot(self, color: str) -> None:
        self.status_dot.itemconfigure(
            self._dot_ring, fill=_mix_color(color, T.PANEL, 0.55))
        self.status_dot.itemconfigure(self._dot_core, fill=color)

    def _build_answer_panel(self) -> None:
        header = tk.Frame(self.answer_panel, bg=T.BG)
        header.pack(fill="x", padx=14, pady=(6, 3))
        self.assistant_orb = tk.Canvas(header, width=20, height=20, bg=T.BG,
                                       highlightthickness=0, bd=0)
        self.assistant_orb.pack(side="left", padx=(0, 7))
        draw_round_rect(self.assistant_orb, 0.5, 0.5, 19.5, 19.5, 9.5,
                        fill=T.ACCENT_DARK, outline=T.ACCENT)
        self.assistant_orb.create_arc(3, 3, 17, 17, start=30, extent=220,
                                      style="arc", outline=T.ACCENT2, width=1)
        self.assistant_orb.create_oval(7, 7, 13, 13, fill=T.ACCENT, outline="")
        self.assistant_orb.create_oval(9, 8, 11, 10, fill="#E8FFFF", outline="")
        self.answer_title = tk.Label(
            header, text="CURSOR", bg=T.BG, fg=T.ACCENT,
            font=self.fonts.label_bold)
        self.answer_title.pack(side="left")
        self.answer_tag = tk.Label(
            header, text="ANALYSIS", bg=T.BG, fg=T.DIM,
            font=self.fonts.tiny)
        self.answer_tag.pack(side="left", padx=(6, 0))
        self.answer_meta = tk.Label(
            header, text="", bg=T.BG, fg=T.FAINT, font=self.fonts.tiny)
        self.answer_meta.pack(side="left", padx=(8, 0))

        self.answer_actions = tk.Frame(header, bg=T.BG)
        self.answer_actions.pack(side="right")
        self.copy_link = self._action_link(self.answer_actions, "COPY",
                                           self._copy_answer)
        self.speak_link = self._action_link(self.answer_actions, "SPEAK",
                                            self.callbacks.on_speak)
        self.stop_link = self._action_link(self.answer_actions, "STOP",
                                           self.callbacks.on_stop, fg=T.ERROR)
        self.new_link = self._action_link(self.answer_actions, "NEW",
                                          self.callbacks.on_new)

        self.answer_body = tk.Frame(
            self.answer_panel, bg=T.ANSWER_BG, highlightthickness=1,
            highlightbackground=T.BORDER_SOFT)
        self.answer_body.pack(fill="both", expand=True, padx=14, pady=(0, 1))
        self.answer_rail = tk.Canvas(
            self.answer_body, width=3, bg=T.ANSWER_BG, highlightthickness=0,
            bd=0)
        self.answer_rail.pack(side="left", fill="y")
        self.answer_rail.bind("<Configure>", lambda _e: self._draw_answer_rail())
        self.answer_text = tk.Text(
            self.answer_body, bg=T.ANSWER_BG, fg=T.TEXT_SOFT,
            font=self.fonts.answer, wrap="word", relief="flat", bd=0,
            highlightthickness=0, padx=12, pady=9, height=6,
            insertwidth=0, cursor="arrow", selectbackground=T.SELECT,
            selectforeground="#FFFFFF", spacing1=1, spacing2=1, spacing3=2)
        self.answer_scroll = ScrollIndicator(
            self.answer_body, self.answer_text, bg=T.ANSWER_BG)
        self.answer_scroll.pack(side="right", fill="y")
        self.answer_text.pack(side="left", fill="both", expand=True)
        self.answer_text.configure(yscrollcommand=self.answer_scroll.set)
        self.answer_text.configure(state="disabled")
        self._setup_answer_tags()

        self.notice_actions = tk.Frame(self.answer_panel, bg=T.BG)
        self.notice_actions.pack(fill="x", padx=14, pady=(0, 6))

    def _draw_answer_rail(self) -> None:
        self.answer_rail.delete("all")
        height = max(1, self.answer_rail.winfo_height())
        self.answer_rail.create_rectangle(
            0, 0, 3, int(height * 0.55), fill=T.ACCENT, outline="")
        self.answer_rail.create_rectangle(
            0, int(height * 0.55), 3, int(height * 0.8), fill=T.ACCENT2,
            outline="")
        self.answer_rail.create_rectangle(
            0, int(height * 0.8), 3, height, fill=T.ACCENT_DARK, outline="")

    def _setup_answer_tags(self) -> None:
        text = self.answer_text
        text.tag_configure("body", font=self.fonts.answer,
                           foreground=T.TEXT_SOFT, spacing1=1, spacing3=3)
        text.tag_configure("muted", font=self.fonts.answer, foreground=T.DIM,
                           spacing1=1, spacing3=3)
        text.tag_configure("h1", font=self.fonts.h1, foreground=T.ACCENT,
                           spacing1=8, spacing3=4)
        text.tag_configure("h2", font=self.fonts.h2, foreground=T.TEXT,
                           spacing1=6, spacing3=3)
        text.tag_configure("bullet", font=self.fonts.answer,
                           foreground=T.TEXT_SOFT, lmargin1=12, lmargin2=24,
                           spacing3=2)
        text.tag_configure("marker", foreground=T.ACCENT)
        text.tag_configure("codeblock", font=self.fonts.code,
                           foreground=T.CODE, background="#07111A",
                           lmargin1=10, lmargin2=10, spacing1=2, spacing3=2)
        text.tag_configure("inline", font=self.fonts.code, foreground=T.ACCENT,
                           background=T.FIELD)
        text.tag_configure("bold", font=self.fonts.answer_bold, foreground=T.TEXT)
        text.tag_configure("italic", font=self.fonts.answer_italic)
        text.tag_configure("link", foreground=T.LINK, underline=True,
                           font=self.fonts.answer)
        text.tag_configure("error_title", font=self.fonts.answer_bold,
                           foreground=T.ERROR, spacing3=4)
        text.tag_configure("notice_title", font=self.fonts.answer_bold,
                           foreground=T.WARN, spacing3=4)
        text.tag_configure("warn", font=self.fonts.answer, foreground=T.WARN)
        text.tag_configure("analyzing", font=self.fonts.label_bold,
                           foreground=T.ACCENT, spacing1=2)
        text.tag_configure("stream", font=self.fonts.answer,
                           foreground=T.TEXT_SOFT, spacing1=1, spacing3=3)

    def _action_link(self, parent: tk.Misc, text: str,
                     command: Callable[[], None],
                     fg: str = T.DIM) -> tk.Label:
        hover = T.ERROR if fg == T.ERROR else T.ACCENT
        label = tk.Label(parent, text=text, bg=T.BG, fg=fg,
                         font=self.fonts.label_bold, cursor="hand2",
                         padx=5, pady=2)
        label.pack(side="right")
        label.bind("<Button-1>", lambda _e: command())
        label.bind("<Enter>", lambda _e: label.configure(fg=hover, bg=T.FIELD))
        label.bind("<Leave>", lambda _e: label.configure(fg=fg, bg=T.BG))
        return label

    def _micro_action(self, parent: tk.Misc, text: str,
                      command: Callable[[], None], *, fg: str = T.MUTED,
                      hover: str = T.ACCENT, bg: str = T.BG) -> tk.Label:
        label = tk.Label(parent, text=text, bg=bg, fg=fg,
                         font=self.fonts.label_bold, cursor="hand2",
                         padx=5, pady=1)
        label.pack(side="right")
        label.bind("<Button-1>", lambda _e: command())
        label.bind("<Enter>", lambda _e: label.configure(fg=hover, bg=T.FIELD))
        label.bind("<Leave>", lambda _e: label.configure(fg=fg, bg=bg))
        return label

    def _build_hints(self) -> None:
        for child in self.hints.winfo_children():
            child.destroy()
        items = [("ENTER", "ask" if self._mode == "ask" else "search"),
                 ("TAB", "web"),
                 ("ESC", "close")]
        for index, (key, hint) in enumerate(items):
            if index:
                tk.Label(self.hints, text=" ", bg=T.BG,
                         font=self.fonts.label).pack(side="left", padx=4)
            make_keycap(self.hints, key, bg=T.BG).pack(side="left")
            make_hint(self.hints, hint, bg=T.BG).pack(side="left", padx=(4, 0))
    # -- mode / provider ---------------------------------------------------

    def set_mode(self, mode: str, notify: bool = False) -> None:
        self._mode = "web" if mode == "web" else "ask"
        if self._mode == "web":
            self.ask_tab.set_style(fill=T.PANEL, fg=T.DIM)
            self.web_tab.set_style(fill="#0A302A", fg=T.MINT)
            self.primary.set_style(fill=T.MINT, fg=T.ON_ACCENT,
                                   hover_fill=T.MINT_HOVER)
            self.primary.set_text("SEARCH")
            self.placeholder.configure(text="Search or open a URL…")
            self.provider_label.configure(text="WEB SEARCH")
            self._update_status_dot(T.MINT)
            self.top_glow.set_colors(T.MINT, T.ACCENT2)
            self.voice_button.place_forget()
            self.entry.place_configure(width=-152)
            self.footer_dot.configure(fg=T.MINT)
            self.footer_hint.configure(text="WEB MODE")
        else:
            self.ask_tab.set_style(fill=T.ACCENT_DARK, fg=T.ACCENT)
            self.web_tab.set_style(fill=T.PANEL, fg=T.DIM)
            self.primary.set_style(fill=T.ACCENT, fg=T.ON_ACCENT,
                                   hover_fill=T.ACCENT_HOVER)
            self.primary.set_text("ASK")
            self.placeholder.configure(text="Ask your screen…")
            self.top_glow.set_colors(T.ACCENT, T.ACCENT2)
            self.voice_button.place(relx=1.0, x=-54, rely=0.5, anchor="center")
            self.entry.place_configure(width=-152)
            self.footer_dot.configure(fg=T.ACCENT)
            self.footer_hint.configure(
                text=f"VOICE  {self._voice_hotkey_text.upper()}")
            self._refresh_provider_label()
        # Screenshots are irrelevant to a web search, so keep the box compact.
        if self._mode == "web":
            self.context_row.pack_forget()
        elif not self.context_row.winfo_ismapped():
            anchor = self.answer_wrap if self._answer_visible else self.footer
            self.context_row.pack(fill="x", padx=14, pady=(6, 0),
                                  before=anchor)
        self._build_hints()
        if self._visible and self.winfo_ismapped():
            self._resize_to_fit()
        if notify:
            self.entry.focus_set()

    def set_provider(self, provider: Provider) -> None:
        self._provider = provider
        self._refresh_provider_label()
        self._set_context(self._capture, rebuild=True)

    def _refresh_provider_label(self) -> None:
        if self._mode == "web":
            self.provider_label.configure(text="WEB SEARCH")
            self._update_status_dot(T.MINT)
            return
        provider = self._provider
        if not provider or not provider.usable:
            self.provider_label.configure(text="NO MODEL")
            self._update_status_dot(T.WARN)
            return
        self.provider_label.configure(text=truncate(provider.model or provider.name, 28))
        color = T.ACCENT if provider.supports_images and provider.send_images else T.WARN
        self._update_status_dot(color)

    # -- capture chip ------------------------------------------------------

    def set_capture(self, capture: Capture | None, rebuild: bool = True) -> None:
        self._capture = capture
        if rebuild:
            self._set_context(capture)

    def _set_context(self, capture: Capture | None, rebuild: bool = True) -> None:
        if not rebuild:
            return
        for child in self.ctx_left.winfo_children():
            child.destroy()
        for child in self.ctx_actions.winfo_children():
            child.destroy()
        self._thumb_photo = None
        self.ctx_accent.configure(bg=T.ACCENT if capture else T.DIM)

        if capture is None:
            icon = tk.Label(self.ctx_left, text="▣", bg=T.PANEL, fg=T.FAINT,
                            font=self.fonts.icon)
            icon.pack(side="left", padx=(1, 8))
            tk.Label(self.ctx_left, text="NO CONTEXT", bg=T.PANEL, fg=T.MUTED,
                     font=self.fonts.label_bold).pack(side="left")
            self._micro_action(self.ctx_actions, "REGION",
                               self.callbacks.on_region, fg=T.MUTED,
                               bg=T.PANEL)
            self._micro_action(self.ctx_actions, "CAPTURE",
                               self.callbacks.on_capture, fg=T.ACCENT,
                               bg=T.PANEL)
            return

        thumb = capture.bitmap.thumbnail(52, 28)
        try:
            photo = tk.PhotoImage(data=base64.b64encode(thumb.png(level=3)))
            self._thumb_photo = photo
            holder = tk.Canvas(self.ctx_left, width=56, height=30, bg=T.PANEL,
                               highlightthickness=0, bd=0, cursor="hand2")
            holder.pack(side="left", padx=(0, 9))
            draw_round_rect(holder, 1, 1, 55, 29, 6, fill=T.FIELD,
                            outline=T.BORDER)
            holder.create_image(28, 15, image=photo)
        except tk.TclError:
            holder = tk.Frame(self.ctx_left, bg=T.FIELD, width=56, height=30)
            holder.pack(side="left", padx=(0, 9))

        provider = self._provider
        if not provider or not provider.usable:
            status, color = "NO MODEL", T.WARN
        elif not provider.supports_images:
            status, color = "TEXT ONLY", T.WARN
        elif not provider.send_images:
            status, color = "IMAGES OFF", T.WARN
        else:
            status, color = "VISION", T.ACCENT

        source = { "screen": "LIVE SCREEN", "region": "REGION",
                   "window": "WINDOW" }.get(capture.source,
                                            capture.source.upper())
        texts = tk.Frame(self.ctx_left, bg=T.PANEL)
        texts.pack(side="left")
        tk.Label(texts, text=f"{source}  {capture.bitmap.width}×{capture.bitmap.height}",
                 bg=T.PANEL, fg=T.TEXT_SOFT,
                 font=self.fonts.label_bold).pack(side="left")
        tk.Label(texts, text="•", bg=T.PANEL, fg=T.FAINT,
                 font=self.fonts.label).pack(side="left", padx=6)
        tk.Label(texts, text=status, bg=T.PANEL, fg=color,
                 font=self.fonts.label_bold).pack(side="left")

        self._micro_action(self.ctx_actions, "REMOVE",
                           self.callbacks.on_remove_capture, fg=T.DIM,
                           hover=T.ERROR, bg=T.PANEL)
        self._micro_action(self.ctx_actions, "REGION",
                           self.callbacks.on_region, fg=T.ACCENT,
                           bg=T.PANEL)

    # -- show / hide -------------------------------------------------------

    def set_query(self, text: str) -> None:
        self.entry.delete(0, "end")
        if text:
            self.entry.insert(0, text)
        self._sync_placeholder()

    def focus_input(self) -> None:
        self.lift()
        self.entry.focus_force()

    def show_launcher(self, provider: Provider, capture: Capture | None = None,
                      mode: str | None = None, query: str = "",
                      voice: bool = False) -> None:
        LOG.debug("show_launcher: enter")
        self._visible = True
        self._busy = False
        self._answer_md = ""
        self._stream_seen = False
        if not voice and self._voice_active:
            self.end_voice()
        self.set_mode(mode or self._mode)
        self.set_provider(provider)
        self.set_capture(capture)
        self._reset_answer_panel()
        self.set_query(query)
        if voice:
            self.begin_voice()
        self._monitor = winutil.monitor_for_cursor()
        target_width = int(self.BASE_WIDTH * self._scale)
        self._width = min(target_width,
                          max(460, self._monitor.work.width - 40))
        self.update_idletasks()
        height = self._desired_height()
        self._x, self._y = self._initial_position(height)
        self.geometry(winutil.geometry_string(self._width, height,
                                              self._x, self._y))
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.update_idletasks()
        self._style_window()
        self._shown_at = time.monotonic()
        self._focus_acquired = winutil.force_foreground(
            getattr(self, "_hwnd", self.winfo_id()))
        if voice:
            self.focus_force()
        else:
            self.entry.focus_force()
            self.entry.icursor("end")
        self._start_focus_watch()
        LOG.debug("show_launcher: %sx%s at %s,%s focus=%s mapped=%s",
                  self._width, height, self._x, self._y,
                  self._focus_acquired, self.winfo_ismapped())

    def begin_voice(self) -> None:
        """Switch the launcher body to the listening stage."""
        if self._voice_active:
            return
        self._voice_active = True
        self.set_mode("ask")
        self.mode_switch.pack_forget()
        for widget in (self.entry_wrap, self.context_row, self.answer_wrap,
                       self.footer):
            widget.pack_forget()
        self.voice_panel.pack(fill="x", padx=14, pady=(8, 0),
                              before=self.bottom_space)
        self.voice_stage.start(bool(self._capture))
        if self._visible and self.winfo_ismapped():
            self._resize_to_fit()
        self.focus_force()

    def end_voice(self) -> None:
        """Restore the normal composer after voice input."""
        if not self._voice_active:
            return
        self._voice_active = False
        self.voice_stage.stop()
        self.voice_panel.pack_forget()
        self.mode_switch.pack(side="right", padx=(0, 10))
        self.entry_wrap.pack(fill="x", padx=14, pady=(8, 0),
                             before=self.bottom_space)
        if self._mode == "ask":
            self.context_row.pack(fill="x", padx=14, pady=(6, 0),
                                  before=self.bottom_space)
        if self._answer_visible:
            self.answer_wrap.pack(fill="both", expand=True,
                                  before=self.bottom_space)
        self.footer.pack(fill="x", padx=14, pady=(7, 0),
                         before=self.bottom_space)
        if self._visible:
            self._resize_to_fit()
            self.entry.focus_set()

    def set_voice_state(self, state: str, detail: str = "") -> None:
        self.voice_stage.set_state(state, detail)

    def set_voice_level(self, level: float) -> None:
        self.voice_stage.set_level(level)

    def set_voice_context(self, has_screen: bool) -> None:
        self.voice_stage._screen = bool(has_screen)
        if self._voice_active:
            self.voice_stage.set_state("listening")

    def hide(self) -> None:
        self._visible = False
        self._focus_acquired = False
        if self._voice_active:
            self.end_voice()
        self._stop_thinking()
        if self._focus_job:
            try:
                self.after_cancel(self._focus_job)
            except tk.TclError:
                pass
            self._focus_job = None
        self.withdraw()

    def suspend_for_capture(self) -> None:
        self._visible = False
        if self._focus_job:
            try:
                self.after_cancel(self._focus_job)
            except tk.TclError:
                pass
            self._focus_job = None
        self.withdraw()
        self.update_idletasks()
        self.update()

    def resume_after_capture(self, capture: Capture | None = None) -> None:
        self._visible = True
        if capture is not None:
            self.set_capture(capture)
        self._resize_to_fit()
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.update_idletasks()
        self._style_window()
        self._focus_acquired = winutil.force_foreground(
            getattr(self, "_hwnd", self.winfo_id()))
        self.entry.focus_force()
        self._shown_at = time.monotonic()
        self._start_focus_watch()

    def toggle_visible(self) -> bool:
        if self._visible:
            return False
        return True

    @property
    def is_visible(self) -> bool:
        if not self._visible:
            return False
        try:
            return bool(self.winfo_ismapped())
        except tk.TclError:
            return False

    def _desired_height(self) -> int:
        self.update_idletasks()
        return self.inner.winfo_reqheight() + 2

    def _initial_position(self, height: int) -> tuple[int, int]:
        px, py = winutil.get_cursor_pos()
        work = self._monitor.work
        margin = 12
        x = px - 90
        x = max(work.left + margin, min(x, work.right - self._width - margin))
        y = py + 26
        if y + height > work.bottom - margin:
            y = py - height - 18
        y = max(work.top + margin, min(y, work.bottom - height - margin))
        return int(x), int(y)

    def _apply_geometry(self, height: int) -> None:
        work = self._monitor.work
        height = min(height, work.height - 24)
        y = self._y
        if y + height > work.bottom - 12:
            y = work.bottom - 12 - height
        y = max(work.top + 12, y)
        self._y = int(y)
        self.geometry(winutil.geometry_string(self._width, height,
                                              self._x, self._y))

    def _style_window(self) -> None:
        try:
            hwnd = int(self.wm_frame(), 16)
        except (tk.TclError, ValueError):
            hwnd = self.winfo_id()
        winutil.make_tool_window(hwnd)
        winutil.round_corners(hwnd, True)
        winutil.set_border_color(hwnd, winutil.colorref("#163848"))
        self._hwnd = hwnd

    def _our_hwnds(self) -> set[int]:
        hwnds = set(self._aux_windows)
        try:
            hwnds.add(int(self.wm_frame(), 16))
        except (tk.TclError, ValueError):
            hwnds.add(self.winfo_id())
        return hwnds

    def add_aux_window(self, hwnd: int) -> None:
        self._aux_windows.add(int(hwnd))

    def remove_aux_window(self, hwnd: int) -> None:
        self._aux_windows.discard(int(hwnd))

    def _start_focus_watch(self) -> None:
        if self._focus_job:
            try:
                self.after_cancel(self._focus_job)
            except tk.TclError:
                pass
        self._focus_job = self.after(500, self._watch_focus)

    def _watch_focus(self) -> None:
        self._focus_job = None
        if not self._visible or not self._hide_on_focus_loss:
            return
        if self._aux_windows:
            self._focus_job = self.after(500, self._watch_focus)
            return
        if time.monotonic() - self._shown_at < 0.7:
            self._focus_job = self.after(250, self._watch_focus)
            return
        ours = self._our_hwnds()
        foreground_ours = winutil.foreground_is_ours(ours)
        if not self._focus_acquired:
            # Some window managers refuse foreground activation (for example
            # when the launcher was opened over IPC). Keep the box on screen
            # instead of hiding it instantly in that case.
            if foreground_ours:
                self._focus_acquired = True
            else:
                self._focus_job = self.after(500, self._watch_focus)
                return
        if not foreground_ours:
            self.callbacks.on_close()
            return
        self._focus_job = self.after(400, self._watch_focus)

    # -- input handling ----------------------------------------------------

    def _sync_placeholder(self, _event=None) -> None:
        if self.entry.get():
            self.placeholder.place_forget()
        else:
            self.placeholder.place(x=32, rely=0.5, anchor="w")

    def _entry_focus_in(self, _event=None) -> None:
        self.entry_wrap.set_focused(True)
        self.prompt_mark.configure(fg=T.ACCENT_HOVER)
        self._sync_placeholder()

    def _entry_focus_out(self, _event=None) -> None:
        self.entry_wrap.set_focused(False)
        self.prompt_mark.configure(fg=T.ACCENT)

    def _submit_event(self, _event=None):
        self._submit_clicked()
        return "break"

    def _submit_clicked(self) -> None:
        if self._busy:
            return
        text = self.entry.get().strip()
        if not text and self._mode == "ask" and self._capture is None:
            self.entry.focus_set()
            return
        if text:
            if not self._history or self._history[-1] != text:
                self._history.append(text)
            self._history_index = len(self._history)
        self._last_query = text
        self.callbacks.on_submit(text, self._mode)

    def _toggle_mode_event(self, _event=None):
        self.set_mode("web" if self._mode == "ask" else "ask", notify=True)
        return "break"

    def _clear_entry(self, _event=None):
        self.entry.delete(0, "end")
        self._sync_placeholder()
        return "break"

    def _history_up(self, _event=None):
        if not self._history:
            return "break"
        self._history_index = max(0, self._history_index - 1)
        self.entry.delete(0, "end")
        self.entry.insert(0, self._history[self._history_index])
        self._sync_placeholder()
        return "break"

    def _history_down(self, _event=None):
        if not self._history:
            return "break"
        self._history_index = min(len(self._history), self._history_index + 1)
        self.entry.delete(0, "end")
        if self._history_index < len(self._history):
            self.entry.insert(0, self._history[self._history_index])
        self._sync_placeholder()
        return "break"

    def _on_escape(self, _event=None):
        if self._voice_active:
            self.callbacks.on_voice_cancel()
            return "break"
        if self._busy:
            self.callbacks.on_stop()
        else:
            self.callbacks.on_close()
        return "break"

    def _on_voice_return(self, _event=None):
        if self._voice_active:
            self.callbacks.on_voice_stop()
            return "break"
        return None

    # -- drag --------------------------------------------------------------

    def _start_drag(self, event):
        self._drag_offset = (event.x_root - self._x, event.y_root - self._y)

    def _on_drag(self, event):
        if not self._drag_offset:
            return
        ox, oy = self._drag_offset
        self._x = event.x_root - ox
        self._y = event.y_root - oy
        self.geometry(winutil.geometry_string(
            self._width, self.winfo_height(), self._x, self._y))

    # -- answer panel ------------------------------------------------------

    def _reset_answer_panel(self) -> None:
        self._stop_thinking()
        self.answer_wrap.pack_forget()
        self._answer_visible = False
        self._busy = False
        self._set_answer_text("")
        self.answer_meta.configure(text="")
        self.answer_tag.configure(text="ANALYSIS", fg=T.DIM)
        self.copy_link.pack_forget()
        self.stop_link.pack_forget()
        self.new_link.pack_forget()
        self._clear_notice_actions()
        self.primary.set_enabled(True)
        self.primary.set_text("SEARCH" if self._mode == "web" else "ASK")

    def start_new(self) -> None:
        self._last_query = ""
        self._reset_answer_panel()
        self.entry.delete(0, "end")
        self._sync_placeholder()
        self._resize_to_fit()
        self.entry.focus_set()

    def _show_answer_panel(self) -> None:
        if not self._answer_visible:
            self.answer_wrap.pack(fill="both", expand=True, before=self.footer)
            self._answer_visible = True
        self._clear_notice_actions()
        self.copy_link.pack_forget()
        self.speak_link.pack_forget()
        self.new_link.pack_forget()
        self.stop_link.pack(side="right")

    def _set_answer_text(self, text: str) -> None:
        self.answer_text.configure(state="normal")
        self.answer_text.delete("1.0", "end")
        if text:
            self.answer_text.insert("1.0", text)
        self.answer_text.configure(state="disabled")

    def _clear_notice_actions(self) -> None:
        for widget in self._notice_buttons:
            widget.destroy()
        self._notice_buttons = []

    def _add_notice_actions(self, actions: list[tuple[str, str, Callable[[], None]]]) -> None:
        self._clear_notice_actions()
        for text, style, command in actions:
            if style == "primary":
                button = PillButton(
                    self.notice_actions, text, command, width=112, height=26,
                    bg=T.BG, fg=T.ON_ACCENT, fill=T.ACCENT,
                    hover_fill=T.ACCENT_HOVER, font=self.fonts.label_bold)
            elif style == "danger":
                button = PillButton(
                    self.notice_actions, text, command, width=100, height=26,
                    bg=T.BG, fg=T.ERROR, fill=T.FIELD, hover_fill=T.FIELD_HOVER,
                    font=self.fonts.label_bold)
            else:
                button = PillButton(
                    self.notice_actions, text, command, width=106, height=26,
                    bg=T.BG, fg=T.TEXT_SOFT, fill=T.FIELD, hover_fill=T.FIELD_HOVER,
                    border=T.BORDER, font=self.fonts.label)
            button.pack(side="left", padx=(0, 6))
            self._notice_buttons.append(button)

    def _render_text(self, blocks: list[tuple[str, str]]) -> None:
        self.answer_text.configure(state="normal")
        self.answer_text.delete("1.0", "end")
        for tag, text in blocks:
            self.answer_text.insert("end", text, tag)
        self.answer_text.configure(state="disabled")
        self.answer_text.yview_moveto(0)

    def begin_answer(self, query: str, provider: Provider | None) -> None:
        self._busy = True
        self._stream_seen = False
        self._answer_md = ""
        self._show_answer_panel()
        self.answer_tag.configure(text="ANALYSIS", fg=T.DIM)
        self.answer_meta.configure(text=truncate(provider.display, 34)
                                   if provider else "")
        self.copy_link.pack_forget()
        self.speak_link.pack_forget()
        self.new_link.pack_forget()
        self.stop_link.pack(side="right")
        self.answer_text.configure(height=4)
        self._render_text([("analyzing", "▰▱▱▱  ANALYZING")])
        self.primary.set_text("WAIT")
        self._start_thinking()
        self._resize_to_fit()

    def _start_thinking(self) -> None:
        self._stop_thinking()
        self._thinking_step = 0
        self._thinking_job = self.after(380, self._animate_thinking)

    def _stop_thinking(self) -> None:
        if self._thinking_job:
            try:
                self.after_cancel(self._thinking_job)
            except tk.TclError:
                pass
            self._thinking_job = None

    def _animate_thinking(self) -> None:
        self._thinking_job = None
        if not self._busy or self._stream_seen:
            return
        self._thinking_step = (self._thinking_step + 1) % 4
        frames = ("▰▱▱▱", "▰▰▱▱", "▰▰▰▱", "▰▰▰▰")
        self._render_text([("analyzing", f"{frames[self._thinking_step]}  ANALYZING")])
        self._thinking_job = self.after(300, self._animate_thinking)

    def append_stream(self, chunk: str) -> None:
        if not chunk:
            return
        if not self._answer_visible:
            self._show_answer_panel()
        if not self._stream_seen:
            self._stream_seen = True
            self._stop_thinking()
            self._set_answer_text("")
        self.answer_text.configure(state="normal")
        self.answer_text.insert("end", chunk, ("stream",))
        self.answer_text.configure(state="disabled")
        self.answer_text.see("end")
        self._answer_md += chunk

    def finish_answer(self, markdown: str, elapsed: float) -> None:
        self._busy = False
        self._stop_thinking()
        self._answer_md = markdown
        self.answer_meta.configure(text=f"{elapsed:.1f}s")
        self.answer_tag.configure(text="ANALYSIS", fg=T.ACCENT)
        self.stop_link.pack_forget()
        self.copy_link.pack(side="right")
        self.speak_link.pack(side="right")
        self.new_link.pack(side="right")
        self.primary.set_enabled(True)
        self.primary.set_text("SEARCH" if self._mode == "web" else "ASK")
        self._render_markdown(markdown)
        self._fit_answer_height(markdown)

    def show_error(self, message: str, retry: Callable[[], None] | None = None) -> None:
        self._busy = False
        self._stop_thinking()
        self._show_answer_panel()
        self.stop_link.pack_forget()
        self.copy_link.pack_forget()
        self.speak_link.pack_forget()
        self.new_link.pack_forget()
        self.answer_meta.configure(text="")
        self.answer_tag.configure(text="ERROR", fg=T.ERROR)
        self._render_text([
            ("error_title", "Couldn’t get an answer\n"),
            ("body", message),
        ])
        self._fit_text_lines(3, 6)
        actions: list[tuple[str, str, Callable[[], None]]] = []
        if retry:
            actions.append(("Try again", "secondary", retry))
        actions.append(("Settings", "primary", self.callbacks.on_settings))
        self._add_notice_actions(actions)
        self.primary.set_enabled(True)
        self.primary.set_text("SEARCH" if self._mode == "web" else "ASK")
        self._resize_to_fit()

    def show_stopped(self, retry: Callable[[], None] | None = None) -> None:
        self._busy = False
        self._stop_thinking()
        self._show_answer_panel()
        self.stop_link.pack_forget()
        self.copy_link.pack_forget()
        self.speak_link.pack_forget()
        self.new_link.pack_forget()
        self.answer_meta.configure(text="")
        self.answer_tag.configure(text="STOPPED", fg=T.DIM)
        self._render_text([("muted", "Stopped.")])
        self.answer_text.configure(height=2)
        if retry:
            self._add_notice_actions([("Try again", "secondary", retry)])
        self.primary.set_enabled(True)
        self.primary.set_text("SEARCH" if self._mode == "web" else "ASK")
        self._resize_to_fit()

    def show_vision_notice(self, provider: Provider,
                           ask_anyway: Callable[[], None]) -> None:
        self._busy = False
        self._show_answer_panel()
        self.stop_link.pack_forget()
        self.copy_link.pack_forget()
        self.speak_link.pack_forget()
        self.new_link.pack_forget()
        self.answer_meta.configure(text="")
        self.answer_tag.configure(text="NOTICE", fg=T.WARN)
        self._render_text([
            ("notice_title", "This model can’t see screenshots\n"),
            ("body", f"{provider.name} works with text only, so the attached image "
                     "would be ignored. Switch to a vision model or ask without "
                     "the screenshot."),
        ])
        self._fit_text_lines(3, 7)
        self._add_notice_actions([
            ("Open settings", "primary", self.callbacks.on_settings),
            ("Ask without it", "secondary", ask_anyway),
        ])
        self._resize_to_fit()

    def show_connect_notice(self, provider: Provider) -> None:
        self._busy = False
        self._show_answer_panel()
        self.stop_link.pack_forget()
        self.copy_link.pack_forget()
        self.speak_link.pack_forget()
        self.new_link.pack_forget()
        self.answer_meta.configure(text="")
        self.answer_tag.configure(text="SETUP", fg=T.WARN)
        detail = provider.issue or "Add a model so CursorAsk can answer questions."
        self._render_text([
            ("notice_title", "Connect a model\n"),
            ("body", detail + "\n"),
            ("muted", "Screenshot stays local until you ask. Web search needs no key."),
        ])
        self._fit_text_lines(3, 6)
        self._add_notice_actions([
            ("Open Settings", "primary", self.callbacks.on_settings),
            ("Search the web", "secondary", lambda: self.set_mode("web", notify=True)),
        ])
        self._resize_to_fit()
        self.primary.set_enabled(True)
        self.primary.set_text("SEARCH" if self._mode == "web" else "ASK")

    def show_empty_notice(self) -> None:
        self._show_answer_panel()
        self._render_text([
            ("body", "Ask a question about what’s on screen, or attach a screenshot "
                     "and press Enter."),
        ])
        self.answer_text.configure(height=3)
        self._resize_to_fit()

    def _fit_answer_height(self, markdown: str) -> None:
        self._fit_text_lines(min_lines=3, max_lines=12)
        self._resize_to_fit()

    def _fit_text_lines(self, min_lines: int = 3, max_lines: int = 12) -> None:
        """Size the Text to its rendered content, capped to keep the box compact."""
        try:
            self.answer_text.configure(height=min_lines)
            self.update_idletasks()
            count = self.answer_text.count("1.0", "end-1c", "displaylines")
            lines = int(count[0]) if count else min_lines
        except (tk.TclError, TypeError, IndexError):
            lines = min_lines
        self.answer_text.configure(
            height=max(min_lines, min(max_lines, lines)))

    def _resize_to_fit(self) -> None:
        if not self._visible:
            return
        self.update_idletasks()
        height = self._desired_height()
        self._apply_geometry(height)

    def _copy_answer(self) -> None:
        text = self._answer_md.strip()
        if not text:
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self.copy_link.configure(text="COPIED")
        self.after(1200, lambda: self.copy_link.configure(text="COPY"))

    # -- markdown ----------------------------------------------------------

    _INLINE_RE = re.compile(
        r"(\*\*[^*\n]+\*\*|`[^`\n]+`|\*[^*\n]+\*|\[[^\]\n]+\]\([^)\s]+\))")

    def _render_markdown(self, markdown: str) -> None:
        self.answer_text.configure(state="normal")
        self.answer_text.delete("1.0", "end")
        lines = markdown.replace("\r\n", "\n").split("\n")
        in_code = False
        code_lines: list[str] = []
        for raw in lines:
            line = raw.rstrip()
            if line.strip().startswith("```"):
                if in_code:
                    self._insert_code_block(code_lines)
                    code_lines = []
                    in_code = False
                else:
                    in_code = True
                continue
            if in_code:
                code_lines.append(line)
                continue
            stripped = line.strip()
            if not stripped:
                self.answer_text.insert("end", "\n", ("body",))
                continue
            if stripped.startswith("#"):
                level = len(stripped) - len(stripped.lstrip("#"))
                title = stripped[level:].strip()
                self._insert_inline(title, ("h1" if level == 1 else "h2",))
                self.answer_text.insert("end", "\n", ("body",))
                continue
            if stripped.startswith(("- ", "* ", "• ")):
                bullet_text = stripped[2:].strip()
                self.answer_text.insert("end", "▸  ", ("bullet", "marker"))
                self._insert_inline(bullet_text, ("bullet",))
                self.answer_text.insert("end", "\n", ("bullet",))
                continue
            number = re.match(r"^(\d{1,2})[.)]\s+(.*)$", stripped)
            if number:
                self.answer_text.insert("end", f"{number.group(1)}.  ",
                                        ("bullet", "marker"))
                self._insert_inline(number.group(2), ("bullet",))
                self.answer_text.insert("end", "\n", ("bullet",))
                continue
            if stripped.startswith(">"):
                self._insert_inline(stripped.lstrip("> ").strip(), ("muted",))
                self.answer_text.insert("end", "\n", ("muted",))
                continue
            if re.fullmatch(r"[-*_]{3,}", stripped):
                self.answer_text.insert("end", "─" * 46 + "\n", ("muted",))
                continue
            if stripped.startswith("|") and stripped.endswith("|"):
                self.answer_text.insert("end", stripped + "\n", ("inline",))
                continue
            self._insert_inline(line, ("body",))
            self.answer_text.insert("end", "\n", ("body",))
        if in_code and code_lines:
            self._insert_code_block(code_lines)
        self.answer_text.configure(state="disabled")
        self.answer_text.see("1.0")

    def _insert_code_block(self, lines: list[str]) -> None:
        for line in lines:
            self.answer_text.insert("end", line + "\n", ("codeblock",))

    def _insert_inline(self, text: str, base_tags: tuple[str, ...]) -> None:
        position = 0
        link_index = 0
        for match in self._INLINE_RE.finditer(text):
            if match.start() > position:
                self.answer_text.insert("end", text[position:match.start()], base_tags)
            token = match.group(0)
            if token.startswith("**"):
                self.answer_text.insert("end", token[2:-2], base_tags + ("bold",))
            elif token.startswith("`"):
                self.answer_text.insert("end", token[1:-1], ("inline",))
            elif token.startswith("["):
                label, _, url = token[1:-1].partition("](")
                url = url[:-1]
                tag = f"link{link_index}"
                link_index += 1
                self.answer_text.tag_configure(tag, foreground=T.LINK, underline=True)
                self.answer_text.insert("end", label, ("link", tag))
                self.answer_text.tag_bind(
                    tag, "<Button-1>",
                    lambda _e, target=url: self._open_link(target))
                self.answer_text.tag_bind(
                    tag, "<Enter>",
                    lambda _e: self.answer_text.configure(cursor="hand2"))
                self.answer_text.tag_bind(
                    tag, "<Leave>",
                    lambda _e: self.answer_text.configure(cursor="arrow"))
            elif token.startswith("*"):
                self.answer_text.insert("end", token[1:-1], base_tags + ("italic",))
            position = match.end()
        if position < len(text):
            self.answer_text.insert("end", text[position:], base_tags)

    def _open_link(self, url: str) -> None:
        if url.startswith("#"):
            return
        if not re.match(r"^https?://", url, re.IGNORECASE):
            url = "https://" + url
        webbrowser.open(url)

    # -- misc --------------------------------------------------------------

    def flash_entry_hint(self, text: str) -> None:
        self.placeholder.configure(text=text, fg=T.WARN)
        self.placeholder.place(x=32, rely=0.5, anchor="w")
        self.after(1600, lambda: (self.placeholder.configure(
            text="Ask your screen…" if self._mode == "ask"
            else "Search or open a URL…", fg=T.FAINT), self._sync_placeholder()))

    def destroy_launcher(self) -> None:
        self._stop_thinking()
        if self._focus_job:
            try:
                self.after_cancel(self._focus_job)
            except tk.TclError:
                pass
        self.destroy()


# ---------------------------------------------------------------------------
# Toast
# ---------------------------------------------------------------------------

class Toast(tk.Toplevel):
    """Small non-interactive status popup near the bottom-right corner."""

    def __init__(self, master: tk.Misc, title: str, body: str = "",
                 accent: str = T.ACCENT, duration: int = 3200):
        super().__init__(master)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=T.BORDER)
        self.withdraw()
        fonts = Fonts(self)
        outer = tk.Frame(self, bg=T.BORDER)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        panel = tk.Frame(outer, bg=T.BG_SOFT)
        panel.pack(fill="both", expand=True)
        strip = tk.Frame(panel, bg=accent, width=3)
        strip.pack(side="left", fill="y")
        content = tk.Frame(panel, bg=T.BG_SOFT)
        content.pack(side="left", fill="both", expand=True, padx=14, pady=11)
        tk.Label(content, text=title, bg=T.BG_SOFT, fg=T.TEXT,
                 font=fonts.toast_title).pack(anchor="w")
        if body:
            tk.Label(content, text=body, bg=T.BG_SOFT, fg=T.MUTED,
                     font=fonts.toast_body, justify="left",
                     wraplength=330).pack(anchor="w", pady=(3, 0))
        self.update_idletasks()
        width = max(self.winfo_reqwidth(), 260)
        height = self.winfo_reqheight()
        mon = winutil.monitor_for_cursor()
        x = mon.work.right - width - 20
        y = mon.work.bottom - height - 20
        self.geometry(winutil.geometry_string(width, height, x, y))
        self.deiconify()
        self.lift()
        try:
            hwnd = int(self.wm_frame(), 16)
            winutil.round_corners(hwnd, True)
            winutil.make_tool_window(hwnd)
            winutil.set_border_color(hwnd, winutil.colorref("#163848"))
        except (tk.TclError, ValueError):
            pass
        self.after(duration, self._close)

    def _close(self) -> None:
        try:
            self.destroy()
        except tk.TclError:
            pass
