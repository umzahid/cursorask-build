"""CursorAsk launcher.

Usage:
    python cursor_ask.py                # start and open the box
    python cursor_ask.py --hidden       # start in the background (hotkey only)
    python cursor_ask.py --settings     # open settings immediately
    python cursor_ask.py --status       # is it running?
    python cursor_ask.py --quit         # stop a running instance
    python cursor_ask.py --capture-test shot.png
"""

from __future__ import annotations

import argparse
import ctypes
import sys
from pathlib import Path


def _fatal(title: str, message: str) -> None:
    try:
        if sys.platform == "win32":
            ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
        else:
            print(f"{title}: {message}", file=sys.stderr)
    except Exception:
        print(f"{title}: {message}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="CursorAsk",
        description="A cursor-first screen assistant triggered by a hotkey.")
    parser.add_argument("--config", type=Path, help="path to config.json")
    parser.add_argument("--settings", action="store_true",
                        help="open the settings dialog on start")
    parser.add_argument("--ask", default="", metavar="TEXT",
                        help="open the launcher with a question pre-filled")
    parser.add_argument("--voice", action="store_true",
                        help="open the voice agent and start listening")
    parser.add_argument("--hidden", action="store_true",
                        help="start in the background without opening the box")
    parser.add_argument("--status", action="store_true",
                        help="report whether CursorAsk is running")
    parser.add_argument("--quit", action="store_true",
                        help="stop a running CursorAsk instance")
    parser.add_argument("--capture-test", metavar="PNG",
                        help="save a screenshot to PNG and exit")
    parser.add_argument("--no-toast", action="store_true",
                        help="skip the ready notification")
    parser.add_argument("--version", action="store_true")
    args = parser.parse_args(argv)

    from cursorask import __version__, winutil
    from cursorask.config import (Config, ConfigError, DEFAULT_HOTKEY,
                                  DEFAULT_REGION_HOTKEY, DEFAULT_VOICE_HOTKEY,
                                  default_config_path)
    winutil.enable_dpi_awareness()

    if args.version:
        print(f"CursorAsk {__version__}")
        return 0

    if args.capture_test:
        from cursorask.capture import grab_monitor
        import time
        started = time.perf_counter()
        capture = grab_monitor()
        target = Path(args.capture_test).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(capture.bitmap.png())
        print(f"{target}  {capture.bitmap.width}x{capture.bitmap.height}  "
              f"{(time.perf_counter() - started):.2f}s")
        return 0

    if args.status:
        from cursorask.app import find_instance
        from cursorask.hotkey import pretty_hotkey
        from cursorask.config import data_dir
        try:
            cfg = Config.load(args.config)
            base_port = int(cfg.get("port"))
            configured = str(cfg.get("hotkey") or DEFAULT_HOTKEY)
            region = str(cfg.get("region_hotkey") or DEFAULT_REGION_HOTKEY)
            voice = str(cfg.get("voice_hotkey") or DEFAULT_VOICE_HOTKEY)
        except (ConfigError, ValueError, OSError):
            base_port = 53911
            configured = DEFAULT_HOTKEY
            region = DEFAULT_REGION_HOTKEY
            voice = DEFAULT_VOICE_HOTKEY
        port = find_instance(base_port)
        if port:
            print(f"CursorAsk is running (local handoff port {port}).")
            print(f"Open it with the hotkey ({pretty_hotkey(configured)}) "
                  "or by running run.bat.")
            print(f"Region screenshot hotkey: {pretty_hotkey(region)}.")
            print(f"Voice hotkey: {pretty_hotkey(voice)}.")
            print(f"Log: {data_dir() / 'cursorask.log'}")
            print("Stop it with stop.bat.")
            return 0
        print("CursorAsk is not running.")
        print("Start it with run.bat.")
        return 1

    if args.quit:
        from cursorask.app import find_instance, send_command
        try:
            base_port = int(Config.load(args.config).get("port"))
        except (ConfigError, ValueError, OSError):
            base_port = 53911
        port = find_instance(base_port)
        if not port:
            print("CursorAsk is not running.")
            return 1
        send_command(port, "quit")
        print(f"Stopped CursorAsk on port {port}.")
        return 0

    from cursorask.app import CursorAskApp
    handoff = "show"
    if args.settings:
        handoff = "settings"
    elif args.ask:
        handoff = "ask\t" + args.ask.replace("\t", " ").replace("\n", " ")[:800]
    elif args.voice:
        handoff = "voice"
    elif args.hidden:
        handoff = "noop"
    try:
        app = CursorAskApp(args.config, no_toast=args.no_toast, handoff=handoff)
    except ConfigError as exc:
        _fatal("CursorAsk — configuration error", str(exc))
        return 2
    except Exception as exc:  # pragma: no cover - last-resort startup guard
        _fatal("CursorAsk — could not start", str(exc))
        return 3

    if not app.is_primary:
        if args.settings:
            print("CursorAsk is already running; opened Settings.")
        elif args.ask:
            print("CursorAsk is already running; opened the launcher.")
        elif args.voice:
            print("CursorAsk is already running; started voice input.")
        elif args.hidden:
            print("CursorAsk is already running in the background.")
        else:
            print("CursorAsk is already running; asked it to show.")
        return 0

    try:
        app.run(open_settings=args.settings, prefill=args.ask,
                open_launcher=not (args.settings or args.ask or args.hidden
                                   or args.voice),
                open_voice=args.voice)
    except KeyboardInterrupt:
        app.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
