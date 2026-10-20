"""Drag-to-select screenshot overlay."""

from __future__ import annotations

import base64
import tkinter as tk
from typing import Callable

from . import winutil
from .capture import Bitmap, Capture
from .ui import T, Fonts


class RegionSelector(tk.Toplevel):
    """Full-monitor overlay for drawing a screenshot crop."""

    def __init__(self, master: tk.Misc, capture: Capture,
                 on_done: Callable[[Bitmap | None], None]):
        super().__init__(master)
        self._capture = capture
        self._bitmap = capture.bitmap
        self._on_done = on_done
        self._finished = False
        self._start: tuple[int, int] | None = None
        self._selection: tuple[int, int, int, int] | None = None
        self._fonts = Fonts(self)
        mon = capture.monitor
        self._origin = (mon.bounds.left, mon.bounds.top)
        width, height = self._bitmap.width, self._bitmap.height

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg="#000000")
        self.geometry(winutil.geometry_string(width, height,
                                              mon.bounds.left, mon.bounds.top))
        self.canvas = tk.Canvas(self, width=width, height=height, bg="#000000",
                                highlightthickness=0, bd=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)

        self._photo = tk.PhotoImage(
            data=base64.b64encode(self._bitmap.png(level=2)))
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)

        self._dims = [
            self.canvas.create_rectangle(0, 0, 0, 0, fill="#000000",
                                         outline="", stipple="gray75")
            for _ in range(4)
        ]
        self._selection_rect = self.canvas.create_rectangle(
            0, 0, 0, 0, outline=T.ACCENT, width=2, state="hidden")
        self._size_text = self.canvas.create_text(
            0, 0, text="", anchor="nw", fill="#FFFFFF",
            font=("Segoe UI", 10, "bold"), state="hidden")
        self._size_bg = self.canvas.create_rectangle(
            0, 0, 0, 0, fill=T.FIELD, outline=T.BORDER, state="hidden")

        self._hint_shadow = self.canvas.create_rectangle(
            0, 0, 0, 0, fill=T.FIELD, outline=T.BORDER)
        self._hint_accent = self.canvas.create_rectangle(
            0, 0, 0, 0, fill=T.ACCENT, outline="")
        self._hint_text = self.canvas.create_text(
            0, 0,
            text="◌  DRAG TO SELECT     ·     ENTER  FULL MONITOR     ·     ESC  CANCEL",
            fill=T.TEXT, font=self._fonts.body)
        self._brand = self.canvas.create_text(
            0, 0, text="CURSORASK  //  SCREENSHOT", anchor="nw",
            fill=T.ACCENT2, font=self._fonts.label_bold)

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<ButtonPress-3>", lambda _e: self._finish(None))
        self.bind("<Escape>", lambda _e: self._finish(None))
        self.bind("<Return>", lambda _e: self._finish_full())
        self.bind("<KP_Enter>", lambda _e: self._finish_full())

        self._layout_chrome()
        self.deiconify()
        self.lift()
        self.focus_force()
        self.after(30, self._grab)
        self.after(30, self._style)

    def _layout_chrome(self) -> None:
        width, height = self._bitmap.width, self._bitmap.height
        hint_w = min(620, max(420, width - 120))
        x1 = (width - hint_w) / 2
        y1 = 18
        self.canvas.coords(self._hint_shadow, x1, y1, x1 + hint_w, y1 + 42)
        self.canvas.coords(self._hint_accent, x1, y1 + 42, x1 + hint_w, y1 + 44)
        self.canvas.coords(self._hint_text, width / 2, y1 + 21)
        self.canvas.coords(self._brand, 22, 24)
        self._paint_dims(None)
    def _style(self) -> None:
        try:
            hwnd = int(self.wm_frame(), 16)
            winutil.make_tool_window(hwnd)
            winutil.round_corners(hwnd, False)
        except (tk.TclError, ValueError):
            pass

    def _grab(self) -> None:
        try:
            self.grab_set()
        except tk.TclError:
            pass

    # -- selection ---------------------------------------------------------

    def _paint_dims(self, rect: tuple[int, int, int, int] | None) -> None:
        width, height = self._bitmap.width, self._bitmap.height
        if rect is None:
            top_rect = (0, 0, width, height)
            bottom_rect = (0, 0, 0, 0)
            left_rect = (0, 0, 0, 0)
            right_rect = (0, 0, 0, 0)
        else:
            left, top, right, bottom = rect
            top_rect = (0, 0, width, top)
            bottom_rect = (0, bottom, width, height)
            left_rect = (0, top, left, bottom)
            right_rect = (right, top, width, bottom)
        for item, coords in zip(self._dims, (top_rect, bottom_rect, left_rect, right_rect)):
            self.canvas.coords(item, *coords)
        self.canvas.tag_raise(self._selection_rect)
        self.canvas.tag_raise(self._size_bg)
        self.canvas.tag_raise(self._size_text)
        self.canvas.tag_raise(self._hint_shadow)
        self.canvas.tag_raise(self._hint_accent)
        self.canvas.tag_raise(self._hint_text)
        self.canvas.tag_raise(self._brand)

    def _update_selection(self, x1: int, y1: int, x2: int, y2: int) -> None:
        x1, x2 = sorted((max(0, x1), min(self._bitmap.width, x2)))
        y1, y2 = sorted((max(0, y1), min(self._bitmap.height, y2)))
        self._selection = (x1, y1, x2, y2)
        self.canvas.coords(self._selection_rect, x1, y1, x2, y2)
        self.canvas.itemconfigure(self._selection_rect, state="normal")
        label = f"{x2 - x1} × {y2 - y1}"
        tx, ty = x1 + 10, y1 + 10
        if ty + 28 > self._bitmap.height:
            ty = max(4, y1 - 30)
        if tx + 92 > self._bitmap.width:
            tx = max(4, x2 - 96)
        self.canvas.itemconfigure(self._size_text, text=label, state="normal")
        self.canvas.coords(self._size_text, tx + 7, ty + 5)
        self.canvas.itemconfigure(self._size_bg, state="normal")
        self.canvas.coords(self._size_bg, tx, ty, tx + 86, ty + 26)
        self.canvas.tag_raise(self._size_bg)
        self.canvas.tag_raise(self._size_text)
        self._paint_dims((x1, y1, x2, y2))

    def _on_press(self, event) -> None:
        self._start = (event.x, event.y)
        self._selection = None
        self.canvas.itemconfigure(self._selection_rect, state="hidden")
        self.canvas.itemconfigure(self._size_text, state="hidden")
        self.canvas.itemconfigure(self._size_bg, state="hidden")
        self._paint_dims(None)

    def _on_drag(self, event) -> None:
        if not self._start:
            return
        x1, y1 = self._start
        self._update_selection(x1, y1, event.x, event.y)

    def _on_release(self, event) -> None:
        if not self._start:
            return
        x1, y1 = self._start
        self._start = None
        self._update_selection(x1, y1, event.x, event.y)
        selection = self._selection
        if not selection or (selection[2] - selection[0]) < 12 or (selection[3] - selection[1]) < 12:
            self.canvas.itemconfigure(self._selection_rect, state="hidden")
            self.canvas.itemconfigure(self._size_text, state="hidden")
            self.canvas.itemconfigure(self._size_bg, state="hidden")
            self._selection = None
            self._paint_dims(None)
            return
        left, top, right, bottom = selection
        crop = self._bitmap.crop(left, top, right - left, bottom - top)
        self._finish(crop)

    def _finish_full(self) -> None:
        self._finish(self._bitmap)

    def _finish(self, bitmap: Bitmap | None) -> None:
        if self._finished:
            return
        self._finished = True
        try:
            self.grab_release()
        except tk.TclError:
            pass
        try:
            self.destroy()
        finally:
            if self._on_done:
                self._on_done(bitmap)
