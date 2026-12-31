"""The runtime builds every module of `main` the same way: class(configuration, manifest)."""
from __future__ import annotations

import inspect
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ROOT / "src"
sys.path.insert(0, str(SOURCE_ROOT))

from _runtime.app.class_builder import ClassBuilder  # noqa: E402
from _runtime.app.class_loader import ClassLoader  # noqa: E402


def modules_of_main() -> dict:
    manifest = json.loads((ROOT / "resources/agents-system.module.template.json").read_text(encoding="utf-8"))
    for child in manifest["children"]:
        child["absolute_module_path"] = child["absolute_module_path"].replace("${MODULES_DIR}", str(SOURCE_ROOT))
    return manifest


class ConfigurationContractTests(unittest.TestCase):
    def test_applications_take_the_configuration_and_their_manifest(self) -> None:
        entries = ClassLoader(modules_of_main()).getClasses()
        self.assertEqual(set(entries), {"agents_system", "agents_manager"})
        for name, entry in entries.items():
            with self.subTest(name):
                parameters = inspect.signature(ClassBuilder(None)._load_class(entry).__init__).parameters
                self.assertEqual(list(parameters), ["self", "configuration", "manifests"])

    def test_obsolete_configuration_services_are_removed(self) -> None:
        self.assertFalse((SOURCE_ROOT / "agents_system_cli/app/services/runtime.py").exists())
        for name in ("environment.py", "installation.py", "status.py", "system.py"):
            self.assertFalse((SOURCE_ROOT / "agents_system/app/services" / name).exists())


if __name__ == "__main__":
    unittest.main()
