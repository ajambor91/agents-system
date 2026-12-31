"""The main runtime builds its modules from the manifest and reports the one that cannot be built."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from _runtime.app.class_builder import ClassBuilder, ClassBuildError  # noqa: E402
from _runtime.app.class_loader import ClassLoader  # noqa: E402
from tests.test_environment import modules_of_main  # noqa: E402


class Settings:
    INSTALLED_MODULES_DIR = "/nonexistent/agents-system-test"
    SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET = "/nonexistent/agents-system-test.sock"
    MAX_MESSAGE_BYTES_BASE = "1024"
    MAX_MESSAGE_BYTES_MULTIPLIER = "1024"


class RuntimeTests(unittest.TestCase):
    def test_one_configuration_serves_every_module_and_the_tree_is_built_once(self) -> None:
        configuration = Settings()
        builder = ClassBuilder(ClassLoader(modules_of_main()), configuration)
        instances = builder.build_class_tree()
        self.assertEqual(set(instances), {"agents_system", "agents_manager"})
        self.assertIs(instances["agents_system"].instance_object._configuration, configuration)
        self.assertIs(instances["agents_manager"].instance_object._app_service._socket._configuration, configuration)
        self.assertIs(builder.build_class_tree()["agents_system"], instances["agents_system"])

    def test_a_module_that_cannot_be_built_is_named(self) -> None:
        with self.assertLogs("_runtime", "ERROR"), self.assertRaisesRegex(ClassBuildError, "agents_"):
            ClassBuilder(ClassLoader(modules_of_main())).build_class_tree()

    def test_modules_of_other_runtimes_and_without_metadata_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manifest = {"children": [
                {"module_name": "elsewhere", "runtime": ["agents_shell"], "absolute_module_path": "/nonexistent"},
                {"module_name": "client", "runtime": [], "absolute_module_path": "/nonexistent"},
                {"module_name": "bare", "runtime": ["main"], "absolute_module_path": directory},
            ]}
            self.assertEqual(ClassLoader(manifest).getClasses(), {})
        with self.assertRaisesRegex(ValueError, "children"):
            ClassLoader({"children": None})


if __name__ == "__main__":
    unittest.main()
