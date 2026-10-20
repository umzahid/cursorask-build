"""Tests for configuration handling (stdlib unittest)."""

from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from cursorask.config import Config, DEFAULTS, normalize

TMP_ROOT = Path(__file__).resolve().parent / "_tmp"
TMP_ROOT.mkdir(exist_ok=True)


@contextmanager
def local_tempdir():
    """A scratch directory inside the workspace.

    ``tempfile.mkdtemp`` creates Windows directories with an ACL that the DSH
    sandbox denies writes into, so create a plain directory instead.
    """
    path = TMP_ROOT / f"case_{uuid4().hex}"
    path.mkdir(parents=True)
    try:
        yield str(path)
    finally:
        shutil.rmtree(path, ignore_errors=True)


class ConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env_backup = {key: os.environ.get(key) for key in (
            "OPENAI_API_KEY", "DEEPSEEK_API_KEY", "GEMINI_API_KEY",
            "GOOGLE_API_KEY", "CURSORASK_API_KEY")}
        for key in self.env_backup:
            os.environ.pop(key, None)

    def tearDown(self) -> None:
        for key, value in self.env_backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_defaults_and_coercion(self) -> None:
        data = normalize({
            "hotkey": " Ctrl+Alt+Space ",
            "provider": "nonsense",
            "temperature": 9,
            "max_tokens": "42",
            "max_image_dim": 99999,
            "port": "nope",
            "web_engine": "https://example.com/search",
            "auto_capture": "no",
        })
        self.assertEqual(data["hotkey"], "ctrl+alt+space")
        self.assertEqual(data["provider"], "auto")
        self.assertEqual(data["temperature"], 2.0)
        self.assertEqual(data["max_tokens"], 64)
        self.assertEqual(data["max_image_dim"], 4096)
        self.assertEqual(data["port"], DEFAULTS["port"])
        self.assertIn("{query}", data["web_engine"])
        self.assertFalse(data["auto_capture"])
        self.assertEqual(data["region_hotkey"], DEFAULTS["region_hotkey"])
        self.assertEqual(data["voice_enabled"], True)
        self.assertEqual(data["voice_max_seconds"], 15)
        self.assertEqual(
            normalize({"voice_hotkey": " Ctrl+Alt+V "})["voice_hotkey"],
            "ctrl+alt+v")
        self.assertEqual(
            normalize({"region_hotkey": " Ctrl+Shift+R "})["region_hotkey"],
            "ctrl+shift+r")

    @unittest.skipUnless(sys.platform == "darwin", "macOS default migration")
    def test_macos_migrates_conflicting_old_defaults(self) -> None:
        fresh = Config({}, Path("fresh.json"))
        self.assertEqual(fresh.get("hotkey"), "ctrl+shift+space")
        self.assertEqual(fresh.get("region_hotkey"), "ctrl+shift+r")

        old = Config({"hotkey": "ctrl+alt+space",
                      "region_hotkey": "ctrl+alt+r"}, Path("old.json"))
        self.assertEqual(old.get("hotkey"), "ctrl+shift+space")
        self.assertEqual(old.get("region_hotkey"), "ctrl+shift+r")

        custom = Config({"hotkey": "ctrl+alt+k"}, Path("custom.json"))
        self.assertEqual(custom.get("hotkey"), "ctrl+alt+k")

    def test_save_and_load_roundtrip(self) -> None:
        with local_tempdir() as tmp:
            path = Path(tmp) / "config.json"
            config = Config({}, path)
            config.update({"provider": "openai", "model": "gpt-test",
                           "hotkey": "ctrl+shift+f9"})
            config.save()
            self.assertTrue(path.exists())
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["provider"], "openai")
            loaded = Config.load(path)
            self.assertEqual(loaded.get("model"), "gpt-test")
            self.assertEqual(loaded.get("hotkey"), "ctrl+shift+f9")

    def test_loads_config_with_utf8_bom(self) -> None:
        with local_tempdir() as tmp:
            path = Path(tmp) / "config.json"
            path.write_bytes(b'\xef\xbb\xbf{"provider": "ollama", "port": 54001}')
            loaded = Config.load(path)
            self.assertEqual(loaded.get("provider"), "ollama")
            self.assertEqual(loaded.get("port"), 54001)

    def test_api_key_precedence(self) -> None:
        config = Config({"provider": "openai", "api_key": "from-config"},
                        Path("unused.json"))
        self.assertEqual(config.key_for("openai"), "from-config")
        self.assertEqual(config.key_for("deepseek"), "")
        os.environ["OPENAI_API_KEY"] = "from-env"
        os.environ["DEEPSEEK_API_KEY"] = "deepseek-env"
        config2 = Config({"provider": "openai"}, Path("unused.json"))
        self.assertEqual(config2.key_for("openai"), "from-env")
        self.assertEqual(config2.key_for("deepseek"), "deepseek-env")

    def test_hinted_provider(self) -> None:
        config = Config({"provider": "auto"}, Path("unused.json"))
        self.assertEqual(config.hinted_provider(), "")
        os.environ["GEMINI_API_KEY"] = "x"
        self.assertEqual(config.hinted_provider(), "gemini")
        os.environ["OPENAI_API_KEY"] = "x"
        self.assertEqual(config.hinted_provider(), "gemini")
        os.environ.pop("GEMINI_API_KEY")
        self.assertEqual(config.hinted_provider(), "openai")
        config3 = Config({"provider": "deepseek"}, Path("unused.json"))
        self.assertEqual(config3.hinted_provider(), "deepseek")

    def test_bad_json_raises(self) -> None:
        with local_tempdir() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("{nope", encoding="utf-8")
            with self.assertRaises(Exception):
                Config.load(path)


if __name__ == "__main__":
    unittest.main()
