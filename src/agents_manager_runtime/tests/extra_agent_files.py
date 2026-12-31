"""Less important file helpers: links, working copies."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager_runtime.app.services import SystemService, TempFilesService


class LinkTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.source, self.target = Path(temporary.name) / "scripts", Path(temporary.name) / "home" / "scripts"
        self.source.mkdir()
        for name in ("a.sh", "b.sh", "notes.md", "xsh"):
            (self.source / name).write_text(name)
        (self.source / "dir.sh").mkdir()
        self.system = SystemService(object())

    def link(self, extension: str = "sh") -> list[str]:
        return self.system.link_agent_files(self.source, self.target, extension)

    def test_only_files_with_the_extension_are_linked(self) -> None:
        self.assertEqual(self.link(), ["a.sh", "b.sh"])
        self.assertEqual(self.link(".sh"), ["a.sh", "b.sh"], "a second run replaces the links")
        self.assertEqual((self.target / "a.sh").resolve(), (self.source / "a.sh").resolve())

    def test_dangling_links_and_files_are_replaced(self) -> None:
        self.target.mkdir(parents=True)
        (self.target / "a.sh").symlink_to("/nonexistent/a.sh")
        (self.target / "b.sh").write_text("old")
        self.link()
        self.assertEqual([(self.target / name).read_text() for name in ("a.sh", "b.sh")], ["a.sh", "b.sh"])

    def test_a_missing_source_is_an_error_and_creates_nothing(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self.system.link_agent_files(self.source / "none", self.target, "sh")
        self.assertFalse(self.target.exists())


class WorkingCopyTests(unittest.TestCase):
    def test_each_agent_has_its_own_copy_and_a_new_one_starts_empty(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.object(TempFilesService, "_TEMP_DIR", directory):
            service = TempFilesService(object())
            self.assertIsNone(service.get_temp_path("mimir"))
            path = service.create_temp_dir("mimir")
            (path / "old").touch()
            self.assertEqual(service.get_temp_path("mimir"), path)
            self.assertIsNone(service.get_temp_path("sindri"))
            self.assertEqual(list(service.create_temp_dir("mimir").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
