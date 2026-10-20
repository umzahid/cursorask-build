"""The settings dialog (pure Tk, matches the launcher's dark theme)."""

from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk
from typing import Callable

from . import winutil
from .config import Config, ENV_KEYS
from .hotkey import parse_hotkey, pretty_hotkey
from .providers import (LABEL_TO_PROVIDER, PROVIDER_SPECS, ProviderError,
                        default_base_for, default_model_for, provider_choices,
                        resolve_provider, test_connection)
from .ui import T, Fonts, GradientBar, PillButton, Toggle


class SettingsWindow(tk.Toplevel):
    def __init__(self, master: tk.Misc, cfg: Config, active_hotkey: str,
                 hotkey_error: str,
                 on_save: Callable[[dict], tuple[bool, str]],
                 on_quit: Callable[[], None],
                 on_close: Callable[[], None] | None = None):
        super().__init__(master)
        self.cfg = cfg
        self._on_save = on_save
        self._on_quit = on_quit
        self._on_close = on_close
        self._closed = False
        self._testing = False
        self._quit_armed = False
        self._fonts = Fonts(self)
        self._scale = max(1.0, float(self.winfo_fpixels("1i")) / 96.0)
        self.WIDTH = max(560, int(496 * self._scale))
        self._last_provider = str(cfg.get("provider") or "auto")

        self.title("CursorAsk Settings")
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=T.BORDER)
        self.withdraw()
        self._section_index = 0

        self._setup_ttk()
        self._build(active_hotkey, hotkey_error)
        self.bind("<Escape>", lambda _e: self._close())
        self.bind("<Control-Return>", lambda _e: self._save())
        self.after(30, self._show_centered)

    # -- appearance --------------------------------------------------------

    def _setup_ttk(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "CA.TCombobox", fieldbackground=T.FIELD, background=T.FIELD,
            foreground=T.TEXT, arrowcolor=T.MUTED, bordercolor=T.BORDER,
            lightcolor=T.BORDER, darkcolor=T.BORDER, borderwidth=0,
            padding=(8, 6), relief="flat")
        style.map(
            "CA.TCombobox",
            fieldbackground=[("readonly", T.FIELD)],
            foreground=[("readonly", T.TEXT)],
            selectbackground=[("readonly", T.FIELD)],
            selectforeground=[("readonly", T.TEXT)],
            bordercolor=[("readonly", T.FIELD)],
            lightcolor=[("readonly", T.FIELD)],
            darkcolor=[("readonly", T.FIELD)],
            arrowcolor=[("readonly", T.MUTED)],
        )
        self.option_add("*TCombobox*Listbox.background", T.FIELD)
        self.option_add("*TCombobox*Listbox.foreground", T.TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", T.ACCENT_DARK)
        self.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")
        self.option_add("*TCombobox*Listbox.font", ("Segoe UI", 10))
        self.option_add("*TCombobox*Listbox.borderWidth", 0)

    def _show_centered(self) -> None:
        self.update_idletasks()
        width = self.WIDTH
        height = self.winfo_reqheight()
        mon = winutil.monitor_for_cursor()
        work = mon.work
        height = min(height, work.height - 40)
        x = work.left + (work.width - width) // 2
        y = work.top + max(20, (work.height - height) // 2)
        self._x, self._y = x, y
        self.geometry(winutil.geometry_string(width, height, x, y))
        self.deiconify()
        self.lift()
        self.focus_force()
        self.update_idletasks()
        try:
            hwnd = int(self.wm_frame(), 16)
            self.hwnd = hwnd
            winutil.make_tool_window(hwnd)
            winutil.round_corners(hwnd, True)
            winutil.set_border_color(hwnd, winutil.colorref("#163848"))
        except (tk.TclError, ValueError):
            self.hwnd = self.winfo_id()

    # -- layout ------------------------------------------------------------

    def _build(self, active_hotkey: str, hotkey_error: str) -> None:
        outer = tk.Frame(self, bg=T.BORDER)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        panel = tk.Frame(outer, bg=T.BG)
        panel.pack(fill="both", expand=True)
        GradientBar(panel, bg=T.BG, height=2).pack(fill="x")

        titlebar = tk.Frame(panel, bg=T.BG)
        titlebar.pack(fill="x", padx=22, pady=(12, 0))
        titlebar.bind("<ButtonPress-1>", self._start_drag)
        titlebar.bind("<B1-Motion>", self._on_drag)
        heading = tk.Frame(titlebar, bg=T.BG)
        heading.pack(side="left")
        heading.bind("<ButtonPress-1>", self._start_drag)
        heading.bind("<B1-Motion>", self._on_drag)
        tk.Label(heading, text="Settings", bg=T.BG, fg=T.TEXT,
                 font=("Bahnschrift", 14, "bold")).pack(anchor="w")
        tk.Label(heading, text="CURSORASK // SYSTEM CONFIG",
                 bg=T.BG, fg=T.ACCENT2, font=self._fonts.label_bold).pack(anchor="w")
        close = tk.Label(titlebar, text="×", bg=T.BG, fg=T.DIM,
                         font=("Segoe UI", 16), cursor="hand2", padx=6)
        close.pack(side="right")
        close.bind("<Button-1>", lambda _e: self._close())
        close.bind("<Enter>", lambda _e: close.configure(fg=T.TEXT))
        close.bind("<Leave>", lambda _e: close.configure(fg=T.DIM))

        self.body = tk.Frame(panel, bg=T.BG)
        self.body.pack(fill="both", expand=True, padx=22, pady=(10, 0))
        self.body.columnconfigure(1, weight=1)

        row = 0
        row = self._section("MODEL", row)
        row = self._provider_row(row)
        row = self._quality_row(row)

        row = self._section("SCREEN CONTEXT", row)
        row = self._toggle_row(
            row, "Attach a screenshot automatically",
            "Capture the screen (or the active window) the moment you open CursorAsk."
            if sys.platform != "darwin" else
            "Capture the screen the moment you open CursorAsk.",
            "auto_capture")
        if sys.platform != "darwin":
            row = self._toggle_row(
                row, "Capture only the active window",
                "Grabs the window under the pointer instead of the whole monitor.",
                "capture_active_window")
        row = self._toggle_row(
            row, "Send screenshots to the model",
            "Turn off to keep images local. Vision models answer with text only.",
            "send_screenshots")

        row = self._section("VOICE AGENT", row)
        voice_hotkey = pretty_hotkey(str(self.cfg.get("voice_hotkey") or ""))
        row = self._toggle_row(
            row, "Enable the voice agent",
            "Microphone button or global voice hotkey"
            + (f" ({voice_hotkey})" if voice_hotkey else "")
            + ". Speech-to-text and spoken answers need an OpenAI API key "
              "(OpenAI provider or OPENAI_API_KEY).",
            "voice_enabled")
        row = self._toggle_row(
            row, "Speak answers aloud",
            "Read each voice answer after it finishes. You can also press Speak "
            "on any answer.",
            "voice_auto_speak")

        row = self._section("LAUNCHER", row)
        row = self._hotkey_row(row, active_hotkey, hotkey_error)

        divider = tk.Frame(panel, bg=T.BORDER_SOFT, height=1)
        divider.pack(fill="x", padx=22, pady=(10, 0))

        footer = tk.Frame(panel, bg=T.BG)
        footer.pack(fill="x", padx=22, pady=(10, 10))
        self.status_label = tk.Label(
            footer, text="", bg=T.BG, fg=T.MUTED, font=self._fonts.label,
            anchor="w", justify="left", wraplength=290)
        self.status_label.pack(side="left", fill="x", expand=True)
        self.save_btn = PillButton(
            footer, "Save changes", self._save, width=126, height=32,
            bg=T.BG, fg=T.ON_ACCENT, fill=T.ACCENT, hover_fill=T.ACCENT_HOVER,
            font=self._fonts.label_bold)
        self.save_btn.pack(side="right")
        self.test_btn = PillButton(
            footer, "Test connection", self._test, width=124, height=32,
            bg=T.BG, fg=T.TEXT_SOFT, fill=T.FIELD, hover_fill=T.FIELD_HOVER,
            border=T.BORDER, font=self._fonts.label)
        self.test_btn.pack(side="right", padx=(0, 8))

        bottom = tk.Frame(panel, bg=T.BG)
        bottom.pack(fill="x", padx=22, pady=(0, 12))
        self.quit_label = tk.Label(
            bottom, text="Quit CursorAsk", bg=T.BG, fg=T.DIM,
            font=self._fonts.label, cursor="hand2")
        self.quit_label.pack(side="left")
        self.quit_label.bind("<Button-1>", lambda _e: self._quit())
        self.quit_label.bind("<Enter>", lambda _e: self.quit_label.configure(fg=T.ERROR))
        self.quit_label.bind("<Leave>", lambda _e: self.quit_label.configure(fg=T.DIM))
        tk.Label(bottom, text="config.json · stored locally", bg=T.BG,
                 fg=T.FAINT, font=self._fonts.label).pack(side="right")

    def _section(self, title: str, row: int) -> int:
        if self._section_index:
            tk.Frame(self.body, bg=T.BORDER_SOFT, height=1).grid(
                row=row, column=0, columnspan=2, sticky="ew", pady=(2, 12))
            row += 1
        tk.Label(self.body, text=title, bg=T.BG, fg=T.FAINT,
                 font=self._fonts.label_bold).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self._section_index += 1
        return row + 1

    def _field_label(self, row: int, text: str) -> None:
        tk.Label(self.body, text=text, bg=T.BG, fg=T.MUTED,
                 font=self._fonts.label).grid(
            row=row, column=0, sticky="w", padx=(0, 14), pady=(0, 5))

    def _entry(self, value: str, show: str = "") -> tuple[tk.Frame, tk.Entry]:
        wrap = tk.Frame(self.body, bg=T.FIELD, highlightthickness=1,
                        highlightbackground=T.BORDER)
        entry = tk.Entry(wrap, bg=T.FIELD, fg=T.TEXT, insertbackground=T.ACCENT,
                         relief="flat", bd=0, highlightthickness=0,
                         font=self._fonts.body, selectbackground=T.SELECT,
                         selectforeground="#FFFFFF", show=show)
        entry.pack(fill="x", padx=10, pady=7)
        entry.insert(0, value)
        entry.bind("<FocusIn>", lambda _e: wrap.configure(highlightbackground=T.ACCENT))
        entry.bind("<FocusOut>", lambda _e: wrap.configure(highlightbackground=T.BORDER))
        return wrap, entry

    def _provider_row(self, row: int) -> int:
        self._field_label(row, "Provider")
        self.provider_var = tk.StringVar(
            value=self._label_for(str(self.cfg.get("provider") or "auto")))
        self.provider_combo = ttk.Combobox(
            self.body, textvariable=self.provider_var, state="readonly",
            values=provider_choices(), style="CA.TCombobox",
            font=self._fonts.body)
        self.provider_combo.grid(row=row, column=1, sticky="ew", pady=(0, 5))
        self.provider_combo.bind("<<ComboboxSelected>>", self._provider_changed)
        return row + 1

    def _quality_row(self, row: int) -> int:
        self._field_label(row, "Model")
        wrap, self.model_entry = self._entry(
            str(self.cfg.get("model") or ""))
        wrap.grid(row=row, column=1, sticky="ew", pady=(0, 5))
        row += 1

        self._field_label(row, "API key")
        wrap, self.key_entry = self._entry(
            str(self.cfg.get("api_key") or ""), show="•")
        wrap.grid(row=row, column=1, sticky="ew", pady=(0, 2))
        row += 1

        key_help = tk.Frame(self.body, bg=T.BG)
        key_help.grid(row=row, column=1, sticky="w", pady=(0, 6))
        self.key_hint = tk.Label(
            key_help, text="", bg=T.BG, fg=T.FAINT, font=self._fonts.label,
            wraplength=430, justify="left")
        self.key_hint.pack(side="left")
        self.key_link = tk.Label(
            key_help, text="", bg=T.BG, fg=T.LINK, font=self._fonts.label,
            cursor="hand2")
        self.key_link.pack(side="left", padx=(8, 0))
        self.key_link.bind("<Button-1>", lambda _e: self._open_key_page())
        row += 1

        self._field_label(row, "Endpoint")
        wrap, self.base_entry = self._entry(
            str(self.cfg.get("base_url") or ""))
        wrap.grid(row=row, column=1, sticky="ew", pady=(0, 2))
        row += 1
        tk.Label(self.body, text="Leave blank to use the provider default.",
                 bg=T.BG, fg=T.FAINT, font=self._fonts.label).grid(
            row=row, column=1, sticky="w", pady=(0, 6))
        row += 1

        self._update_key_help()
        return row

    def _toggle_row(self, row: int, title: str, description: str,
                    key: str) -> int:
        frame = tk.Frame(self.body, bg=T.BG)
        frame.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        texts = tk.Frame(frame, bg=T.BG)
        texts.pack(side="left", fill="x", expand=True)
        tk.Label(texts, text=title, bg=T.BG, fg=T.TEXT_SOFT,
                 font=self._fonts.body).pack(anchor="w")
        tk.Label(texts, text=description, bg=T.BG, fg="#7C879A",
                 font=self._fonts.label, wraplength=470,
                 justify="left").pack(anchor="w")
        variable = tk.BooleanVar(value=bool(self.cfg.get(key)))
        toggle = Toggle(frame, bool(self.cfg.get(key)),
                        lambda value, var=variable: var.set(value), bg=T.BG)
        toggle.pack(side="right", padx=(16, 2))
        setattr(self, f"_toggle_{key}", toggle)
        setattr(self, f"_var_{key}", variable)
        # Keep the toggle and the variable in sync when saving.
        toggle.bind("<ButtonRelease-1>", lambda _e, t=toggle, v=variable: v.set(t.value),
                    add="+")
        return row + 1

    def _hotkey_row(self, row: int, active_hotkey: str,
                    hotkey_error: str) -> int:
        self._field_label(row, "Global hotkey")
        wrap, self.hotkey_entry = self._entry(
            str(self.cfg.get("hotkey") or "ctrl+alt+space"))
        wrap.grid(row=row, column=1, sticky="ew", pady=(0, 2))
        row += 1
        status = f"Active: {pretty_hotkey(active_hotkey)}" if active_hotkey else "Not active"
        self.hotkey_hint = tk.Label(
            self.body, text=status, bg=T.BG,
            fg=T.WARN if hotkey_error else T.FAINT, font=self._fonts.label,
            anchor="w", justify="left", wraplength=470)
        self.hotkey_hint.grid(row=row, column=1, sticky="w", pady=(0, 4))
        if hotkey_error:
            self.hotkey_hint.configure(
                text=f"{status} · {hotkey_error}")
        return row + 1

    # -- interactions ------------------------------------------------------

    def _label_for(self, provider: str) -> str:
        for label, kind in LABEL_TO_PROVIDER.items():
            if kind == provider:
                return label
        return "Auto-detect"

    def _selected_provider(self) -> str:
        return LABEL_TO_PROVIDER.get(self.provider_var.get(), "auto")

    def _provider_changed(self, _event=None) -> None:
        kind = self._selected_provider()
        previous = self._last_provider
        model = self.model_entry.get().strip()
        base = self.base_entry.get().strip()
        if kind == "auto":
            if model == default_model_for(previous):
                self._replace_entry(self.model_entry, "")
            if base == default_base_for(previous):
                self._replace_entry(self.base_entry, "")
        else:
            if not model or model == default_model_for(previous):
                self._replace_entry(self.model_entry, default_model_for(kind))
            if not base or base == default_base_for(previous):
                self._replace_entry(self.base_entry, default_base_for(kind))
        self._last_provider = kind
        self._update_key_help()

    @staticmethod
    def _replace_entry(entry: tk.Entry, value: str) -> None:
        entry.delete(0, "end")
        entry.insert(0, value)

    def _update_key_help(self) -> None:
        kind = self._selected_provider()
        spec = PROVIDER_SPECS.get(kind)
        if kind == "auto":
            self.key_hint.configure(
                text="Reads OPENAI_API_KEY, DEEPSEEK_API_KEY or GEMINI_API_KEY.")
            self.key_link.configure(text="")
            return
        if not spec:
            return
        env_names = ENV_KEYS.get(kind, ())
        env_found = next((name for name in env_names if os.environ.get(name)), "")
        if env_found:
            self.key_hint.configure(text=f"Using {env_found} from the environment.")
        elif kind == "custom":
            self.key_hint.configure(text="Optional — only if your endpoint needs one.")
        elif spec.requires_key:
            self.key_hint.configure(text="Stored locally in config.json.")
        else:
            self.key_hint.configure(text="No key needed.")
        self.key_link.configure(
            text=("Get a key ↗" if spec.requires_key else "Model library ↗")
            if spec.key_url else "")

    def _open_key_page(self) -> None:
        kind = self._selected_provider()
        spec = PROVIDER_SPECS.get(kind)
        if spec and spec.key_url:
            webbrowser.open(spec.key_url)

    def _collect(self) -> dict:
        kind = self._selected_provider()
        values = {
            "provider": kind,
            "model": self.model_entry.get().strip(),
            "api_key": self.key_entry.get().strip(),
            "base_url": self.base_entry.get().strip(),
            "hotkey": self.hotkey_entry.get().strip().lower(),
        }
        for key in ("auto_capture", "capture_active_window", "send_screenshots",
                    "voice_enabled", "voice_auto_speak"):
            toggle = getattr(self, f"_toggle_{key}", None)
            if toggle is not None:
                values[key] = bool(toggle.value)
        return values

    def _set_status(self, text: str, level: str = "muted") -> None:
        colors = {"muted": T.MUTED, "ok": T.MINT, "error": T.ERROR,
                  "warn": T.WARN}
        self.status_label.configure(text=text, fg=colors.get(level, T.MUTED))

    def _save(self) -> None:
        values = self._collect()
        try:
            parse_hotkey(values["hotkey"])
        except ValueError as exc:
            self._set_status(str(exc), "error")
            self.hotkey_entry.focus_set()
            return
        if sys.platform == "darwin" and values["hotkey"] == "ctrl+alt+space":
            self._set_status(
                "macOS uses Control+Option+Space to switch input sources. "
                "Choose Control+Shift+Space or another shortcut.", "error")
            self.hotkey_entry.focus_set()
            return
        if self._testing:
            return
        ok, message = self._on_save(values)
        if ok:
            self._set_status(message or "Saved.", "ok")
            self.after(220, self._close)
        else:
            self._set_status(message, "error")

    def _test(self) -> None:
        if self._testing:
            return
        self._testing = True
        self.test_btn.set_enabled(False)
        self.test_btn.set_text("Testing…")
        self._set_status("Contacting the provider…", "muted")
        values = self._collect()
        data = dict(self.cfg.data)
        data.update(values)
        temp = Config(data, self.cfg.path)
        provider = resolve_provider(temp)

        def worker() -> None:
            try:
                if not provider.usable:
                    raise ProviderError(provider.issue)
                message = test_connection(provider)
                self.after(0, lambda: self._test_done(message, True))
            except ProviderError as exc:
                text = str(exc)
                self.after(0, lambda: self._test_done(text, False))
            except Exception as exc:  # pragma: no cover - defensive
                text = f"Test failed: {exc}"
                self.after(0, lambda: self._test_done(text, False))

        threading.Thread(target=worker, daemon=True, name="CursorAskTest").start()

    def _test_done(self, message: str, ok: bool) -> None:
        self._testing = False
        try:
            self.test_btn.set_enabled(True)
            self.test_btn.set_text("Test connection")
            self._set_status(message, "ok" if ok else "error")
        except tk.TclError:
            pass

    def _quit(self) -> None:
        if not self._quit_armed:
            self._quit_armed = True
            self.quit_label.configure(text="Click again to quit CursorAsk", fg=T.ERROR)
            self.after(2500, self._disarm_quit)
            return
        self._on_quit()

    def _disarm_quit(self) -> None:
        self._quit_armed = False
        try:
            self.quit_label.configure(text="Quit CursorAsk", fg=T.DIM)
        except tk.TclError:
            pass

    def _close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._on_close:
            try:
                self._on_close()
            except Exception:
                pass
        self.destroy()

    # -- dragging ----------------------------------------------------------

    def _start_drag(self, event) -> None:
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _on_drag(self, event) -> None:
        if not getattr(self, "_drag", None):
            return
        dx, dy = self._drag
        self.geometry(winutil.geometry_string(
            self.winfo_width(), self.winfo_height(),
            event.x_root - dx, event.y_root - dy))
