"""JsonLoader.save_file replaces a file whole or not at all."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from lib.json_loader import JsonLoader


class SaveFileTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / "list.json"

    def test_the_content_comes_back_with_polish_letters(self) -> None:
        self.assertIs(JsonLoader.save_file({"opis": "żółć"}, self.path), True)
        self.assertIn("żółć", self.path.read_text(encoding="utf-8"))
        self.assertEqual(JsonLoader.load(self.path), {"opis": "żółć"})

    def test_the_mode_is_kept_and_a_new_file_follows_the_umask(self) -> None:
        previous = os.umask(0o027)
        self.addCleanup(os.umask, previous)
        JsonLoader.save_file({}, self.path)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o640)
        self.path.chmod(0o604)
        JsonLoader.save_file({"a": 1}, self.path)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o604)

    def test_a_failure_keeps_the_old_file_and_leaves_no_rubbish(self) -> None:
        self.path.write_text('{"old": true}')
        with self.assertRaises(TypeError):
            JsonLoader.save_file({"bad": object()}, self.path)
        for name in ("fsync", "replace"):
            with self.subTest(name), patch(f"lib.json_loader.json_loader.os.{name}", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    JsonLoader.save_file({"new": True}, self.path)
        self.assertEqual(json.loads(self.path.read_text()), {"old": True})
        self.assertEqual(os.listdir(self.directory), ["list.json"])

    def test_a_link_stays_a_link(self) -> None:
        self.path.write_text("{}")
        link = self.directory / "link.json"
        link.symlink_to(self.path)
        JsonLoader.save_file({"a": 1}, link)
        self.assertTrue(link.is_symlink())
        self.assertEqual(json.loads(self.path.read_text()), {"a": 1})


if __name__ == "__main__":
    unittest.main()
