"""Small user-level installer UI bundled into CursorAsk-Setup.exe."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import tkinter as tk
import ctypes
from pathlib import Path

BG = "#05080D"
FIELD = "#0B141E"
BORDER = "#162B3A"
TEXT = "#E8F4FF"
MUTED = "#7E94AB"
ACCENT = "#5FE7FF"
ON_ACCENT = "#021016"
FONT = "Segoe UI"


def bundle_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent.parent


def find_package() -> Path | None:
    root = bundle_root()
    direct = root / "package"
    if (direct / "app" / "CursorAsk.exe").exists():
        return direct
    # Source-mode convenience: use the most recently staged package.
    base = root / "build" / "windows-package"
    candidates = sorted(base.glob("CursorAsk-*"), reverse=True) if base.exists() else []
    for candidate in candidates:
        if (candidate / "app" / "CursorAsk.exe").exists():
            return candidate
    return None


class SetupApp:
    def __init__(self) -> None:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        self.root = tk.Tk()
        self.root.title("CursorAsk Setup")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        self.root.geometry("500x420")
        self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)
        self.package = find_package()
        self.startup = tk.BooleanVar(value=False)
        self._startup_requested = False
        self._build()
        self.root.update_idletasks()
        try:
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            enabled = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 20, ctypes.byref(enabled), ctypes.sizeof(enabled))
        except Exception:
            pass

    def _build(self) -> None:
        outer = tk.Frame(self.root, bg=BORDER)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        panel = tk.Frame(outer, bg=BG)
        panel.pack(fill="both", expand=True)
        accent = tk.Frame(panel, bg=ACCENT, height=2)
        accent.pack(fill="x")

        tk.Label(panel, text="CURSOR // ASK", bg=BG, fg=TEXT,
                 font=(FONT, 10, "bold")).pack(anchor="w", padx=22, pady=(18, 0))
        tk.Label(panel, text="INSTALLER", bg=BG, fg=ACCENT,
                 font=(FONT, 7, "bold")).pack(anchor="w", padx=22)
        tk.Label(panel, text="Install CursorAsk", bg=BG, fg=TEXT,
                 font=("Bahnschrift", 17, "bold")).pack(anchor="w", padx=22,
                                                       pady=(14, 0))
        tk.Label(panel,
                 text="A hotkey-first screen assistant for Windows.",
                 bg=BG, fg=MUTED, font=(FONT, 9)).pack(anchor="w", padx=22,
                                                     pady=(2, 0))

        target = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "CursorAsk"
        tk.Label(panel, text=str(target), bg=FIELD, fg=TEXT,
                 font=("Consolas", 8), anchor="w", padx=10, pady=7,
                 highlightthickness=1, highlightbackground=BORDER).pack(
                     fill="x", padx=22, pady=(16, 0))

        tk.Checkbutton(
            panel, text="Start CursorAsk with Windows",
            variable=self.startup, bg=BG, fg=MUTED, activebackground=BG,
            activeforeground=TEXT, selectcolor=FIELD, font=(FONT, 9),
            highlightthickness=0, bd=0).pack(anchor="w", padx=20, pady=(10, 0))

        self.status = tk.Label(panel, text="No admin rights required.",
                               bg=BG, fg=MUTED, font=(FONT, 8), anchor="w")
        self.status.pack(fill="x", padx=22, pady=(8, 0))

        buttons = tk.Frame(panel, bg=BG)
        buttons.pack(fill="x", padx=22, pady=(12, 14))
        buttons.columnconfigure(0, weight=1)
        self.install = tk.Button(
            buttons, text="INSTALL", command=self._install, bg=ACCENT, fg=ON_ACCENT,
            activebackground="#A9F6FF", activeforeground=ON_ACCENT,
            relief="flat", bd=0, font=(FONT, 8, "bold"), padx=22, pady=7,
            cursor="hand2")
        self.install.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        tk.Button(
            buttons, text="Cancel", command=self.root.destroy, bg=FIELD, fg=MUTED,
            activebackground=BORDER, activeforeground=TEXT, relief="flat", bd=0,
            font=(FONT, 8), padx=16, pady=7, cursor="hand2").grid(
                row=0, column=1, sticky="e")

        if self.package is None:
            self.status.configure(text="Installer payload is missing.", fg="#FF6F91")
            self.install.configure(state="disabled")

    def _install(self) -> None:
        if self.package is None:
            return
        self._startup_requested = bool(self.startup.get())
        self.install.configure(state="disabled", text="INSTALLING…")
        self.status.configure(text="Copying files and creating shortcuts…", fg=ACCENT)
        threading.Thread(target=self._run_install, daemon=True).start()

    def _run_install(self) -> None:
        script = self.package / "Install-CursorAsk.ps1"
        args = [
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(script),
        ]
        if self._startup_requested:
            args.append("-Startup")
        try:
            result = subprocess.run(
                args, capture_output=True, text=True, timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if result.returncode == 0:
                self.root.after(0, self._done)
            else:
                detail = (result.stderr or result.stdout or "Installer failed.").strip()
                self.root.after(0, lambda: self._failed(detail[-500:]))
        except Exception as exc:
            self.root.after(0, lambda: self._failed(str(exc)))

    def _done(self) -> None:
        self.install.configure(text="INSTALLED")
        self.status.configure(text="CursorAsk is installed and starting.", fg=ACCENT)
        self.root.after(1600, self.root.destroy)

    def _failed(self, message: str) -> None:
        self.install.configure(state="normal", text="TRY AGAIN")
        self.status.configure(text=message, fg="#FF6F91", wraplength=430,
                              justify="left")

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    SetupApp().run()
