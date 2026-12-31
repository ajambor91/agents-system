"""asystem agents install: the flags of the manifest, as people type them."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_system_cli.app.exceptions import ApiError
from agents_system_cli.app.services import FlagParser
from lib.modules_catalog import ModulesFactory


def install_command():
    manifest = json.loads((SRC / "agents_manager/resources/agents_manager.module.json").read_text())
    child = {**manifest, "section_name": "agents", "is_menu_option": True, "absolute_module_path": "/x", "runtime": ["main"]}
    return ModulesFactory.create_modules_from_dict({
        "schema_version": 1, "version": 1, "kind": "modules-catalog", "app_module_name": "agents_system",
        "absolute_path": "/x", "children": [child]}).commands["agents.install"]


class InstallFlagsTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temporary.name)
        self.here = Path.cwd()

    def parse(self, *arguments: str) -> dict:
        return {flag.name: flag.value for flag in FlagParser.parse(install_command(), list(arguments))}

    def test_the_habitual_command_works_from_any_directory(self) -> None:
        flags = self.parse("-p", "./agents/mimir/", "-n", "mimir", "-v", "--force")
        self.assertEqual((flags["path"], flags["name"], flags["force"], flags["verbose"]),
                         (str(self.here / "agents/mimir"), "mimir", True, True))

    def test_spaces_in_a_path_need_no_care(self) -> None:
        for arguments in (("-p", "/agents/www copy"), ("--path", "/agents/www copy"), ("--path=/agents/www copy",)):
            self.assertEqual(self.parse(*arguments)["path"], "/agents/www copy")

    def test_a_path_is_required(self) -> None:
        for arguments in (("-n", "mimir"), ("-p",), ("--path=",)):
            with self.subTest(arguments), self.assertRaises(ApiError):
                self.parse(*arguments)

    def test_flags_that_never_worked_are_refused_instead_of_ignored(self) -> None:
        # --dry-run really installed the agent.
        for arguments in (("--dry-run",), ("--model", "x"), ("--user", "x")):
            with self.subTest(arguments), self.assertRaises(ApiError):
                self.parse("-p", "/agents/mimir", *arguments)


if __name__ == "__main__":
    unittest.main()
