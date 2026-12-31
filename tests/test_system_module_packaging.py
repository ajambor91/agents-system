"""The system module: its public API, manifest and the menu of the host wrapper agree."""
from __future__ import annotations

import inspect
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agents_system import Application  # noqa: E402

MANIFEST = json.loads((ROOT / "src/agents_system/resources/agents_system.module.json").read_text())


class SystemModulePackagingTests(unittest.TestCase):
    def test_public_methods_are_the_module_contract(self) -> None:
        public = {name for name, _ in inspect.getmembers(Application, inspect.isfunction) if not name.startswith("_")}
        self.assertEqual(public, {"execute", "help", "initialize"})

    def test_help_knows_every_command_and_refuses_unknown_ones(self) -> None:
        application = Application(object(), MANIFEST)
        for command in MANIFEST["commands"]:
            self.assertEqual(application.help(command["name"])["command"], command)
        self.assertIs(application.help(""), MANIFEST)
        with self.assertRaisesRegex(ValueError, "nothing"):
            application.help("nothing")

    def test_the_repository_manifest_lists_commands_that_exist(self) -> None:
        document = json.loads((ROOT / "manifest.json").read_text())
        for application in document["applications"]:
            for entry in application.get("console_commands", []):
                manifest = json.loads(
                    (ROOT / "src" / application["id"] / "resources" / f"{application['id']}.module.json").read_text())
                command = next(command for command in manifest["commands"] if command["name"] == entry["command"])
                self.assertEqual({flag["long"] for flag in command["flags"]}, set(entry["flags"]), entry["command"])


if __name__ == "__main__":
    unittest.main()
