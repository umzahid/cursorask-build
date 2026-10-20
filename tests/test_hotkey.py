"""Tests for hotkey parsing and the hotkey message loop."""

from __future__ import annotations

import ctypes
import sys
import time
import unittest

from cursorask.hotkey import (MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN,
                              HotkeyManager, HotkeyPoller, _pynput_combo,
                              parse_hotkey, pretty_hotkey)


class HotkeyTests(unittest.TestCase):
    def test_letters_and_modifiers(self) -> None:
        self.assertEqual(parse_hotkey("ctrl+alt+space"), (MOD_CONTROL | MOD_ALT, 0x20))
        self.assertEqual(parse_hotkey("Ctrl + Shift + K"), (MOD_CONTROL | MOD_SHIFT, ord("K")))
        self.assertEqual(parse_hotkey("win+shift+f8"), (MOD_WIN | MOD_SHIFT, 0x77))
        self.assertEqual(parse_hotkey("ctrl+alt+comma")[1], 0xBC)

    def test_single_function_key(self) -> None:
        self.assertEqual(parse_hotkey("f9"), (0, 0x78))

    def test_pretty(self) -> None:
        if sys.platform == "darwin":
            self.assertEqual(pretty_hotkey("ctrl+shift+space"),
                             "Control + Shift + Space")
            self.assertEqual(pretty_hotkey("win+shift+f8"),
                             "Command + Shift + F8")
            self.assertEqual(pretty_hotkey("ctrl+alt+comma"),
                             "Control + Option + ,")
        else:
            self.assertEqual(pretty_hotkey("ctrl+alt+space"),
                             "Ctrl + Alt + Space")
            self.assertEqual(pretty_hotkey("win+shift+f8"),
                             "Win + Shift + F8")
            self.assertEqual(pretty_hotkey("ctrl+alt+comma"),
                             "Ctrl + Alt + ,")

    def test_invalid(self) -> None:
        for value in ("", "ctrl+", "a", "ctrl+alt+banana", "ctrl+a+b", "shift"):
            with self.assertRaises(ValueError, msg=value):
                parse_hotkey(value)


class MacHotkeySyntaxTests(unittest.TestCase):
    def test_pynput_combo(self) -> None:
        self.assertEqual(_pynput_combo("ctrl+alt+space"),
                         "<ctrl>+<alt>+<space>")
        self.assertEqual(_pynput_combo("ctrl+alt+r"), "<ctrl>+<alt>+r")
        self.assertEqual(_pynput_combo("win+shift+f8"),
                         "<cmd>+<shift>+<f8>")
        self.assertEqual(_pynput_combo("ctrl+alt+enter"),
                         "<ctrl>+<alt>+<enter>")


@unittest.skipUnless(sys.platform == "win32", "Windows-only RegisterHotKey")
class HotkeyMessageLoopTests(unittest.TestCase):
    def test_posted_hotkey_reaches_callback(self) -> None:
        fired: list[str] = []
        manager = None
        for spec in ("ctrl+alt+f11", "ctrl+shift+f10", "ctrl+alt+shift+f9"):
            candidate = HotkeyManager([spec], fired.append)
            candidate.start()
            self.assertTrue(candidate.ready.wait(2.0))
            if candidate.registered:
                manager = candidate
                break
            candidate.stop()
        if manager is None:
            self.skipTest("no test hotkey could be registered on this machine")
        try:
            hotkey_id = next(iter(manager._active_ids))
            posted = ctypes.windll.user32.PostThreadMessageW(
                manager._thread_id, 0x0312, hotkey_id, 0)
            self.assertTrue(posted)
            deadline = time.time() + 2
            while time.time() < deadline and not fired:
                time.sleep(0.02)
            self.assertEqual(fired, [manager.registered])
        finally:
            manager.stop()


@unittest.skipUnless(sys.platform == "win32",
                     "The raw-key poller is Windows-only")
class HotkeyPollerTests(unittest.TestCase):
    def test_polling_detects_a_chord_once_per_press(self) -> None:
        state: dict[int, bool] = {}
        fired: list[str] = []
        poller = HotkeyPoller(
            ["ctrl+alt+f10"], fired.append, interval=0.01,
            key_state=lambda vk: state.get(vk, False))
        poller.start()
        try:
            time.sleep(0.04)
            state[0x11] = True   # Ctrl
            state[0x12] = True   # Alt
            time.sleep(0.03)
            state[0x79] = True   # F10
            time.sleep(0.06)
            self.assertEqual(fired, ["ctrl+alt+f10"])
            time.sleep(0.05)     # still held: must not repeat
            self.assertEqual(fired, ["ctrl+alt+f10"])
            state[0x79] = False
            time.sleep(0.04)
            state[0x79] = True
            time.sleep(0.06)
            self.assertEqual(fired, ["ctrl+alt+f10", "ctrl+alt+f10"])
        finally:
            poller.stop()


if __name__ == "__main__":
    unittest.main()
