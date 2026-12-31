"""asystem system: installed module records, modules running in the runtime, its log level."""
from __future__ import annotations

import json
import logging
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agents_system.app.application import Application  # noqa: E402
from agents_system.app.exceptions import ApiError, ConfigurationError, InputError  # noqa: E402
from _runtime.app.instance_manager import InstanceManager  # noqa: E402
from _runtime.app.runtime_api_wrapper import RuntimeApiWrapper  # noqa: E402

MANIFEST = json.loads((ROOT / "src/agents_system/resources/agents_system.module.json").read_text())
INSTALLED, RUNNING = {"installed": True, "running": False}, {"installed": False, "running": True}


class SystemCase(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.installed = Path(temporary.name) / "installed"
        self.installed.mkdir()
        self.settings = type("Settings", (), {"INSTALLED_MODULES_DIR": str(self.installed)})
        self.app = Application(self.settings(), MANIFEST)

    def write(self, name: str, content: object) -> None:
        text = content if isinstance(content, str) else json.dumps({"modules": content})
        (self.installed / name).write_text(text)

    def start_runtime(self, **modules: object) -> None:
        manager = InstanceManager()
        for name, instance in modules.items():
            manager.register(name, type(instance), instance)
        self.app.initialize(RuntimeApiWrapper(manager, Mock(get_agents_system_state=Mock(return_value=None))))


class InstalledTests(SystemCase):
    def names(self) -> list[str]:
        return list(self.app.execute("modules", INSTALLED)["modules"])

    def test_records_of_all_json_files_once_each(self) -> None:
        self.write("a.json", [{"name": "first", "dir": "x"}])
        self.write("b.json", [{"name": "first", "dir": "x"}, {"name": "second", "dir": "y"}])
        self.write("notes.txt", "not json")
        self.assertEqual(self.names(), ["first", "second"])

    def test_nothing_installed_yet_is_an_empty_list(self) -> None:
        self.assertEqual(self.names(), [])
        self.settings.INSTALLED_MODULES_DIR = str(self.installed / "absent")
        self.assertEqual(self.names(), [])
        self.assertIn("(empty)", self.app.execute("modules", INSTALLED)["message"])

    def test_broken_and_contradictory_records_are_errors(self) -> None:
        self.write("a.json", [{"name": "one", "dir": "x"}])
        for document in ([{"name": "one", "dir": "other"}], "{broken", '{"modules": {}}', [{}], [{"name": ""}], "[]"):
            with self.subTest(document=document):
                self.write("b.json", document)
                with self.assertRaises(ConfigurationError):
                    self.names()

    def test_the_directory_must_be_absolute_and_a_directory(self) -> None:
        self.write("file", "")
        for path in ("relative", str(self.installed / ".." / "x"), str(self.installed / "file")):
            with self.subTest(path):
                self.settings.INSTALLED_MODULES_DIR = path
                with self.assertRaises(ConfigurationError):
                    self.names()


class RunningTests(SystemCase):
    def test_running_modules_come_from_the_runtime_sorted_and_serializable(self) -> None:
        self.write("a.json", [{"name": "only-installed"}])
        self.start_runtime(zeta=Mock(), alpha=Mock())
        answer = self.app.execute("modules", RUNNING)
        self.assertEqual(list(answer["modules"]), ["alpha", "zeta"])
        json.dumps(answer)

    def test_without_a_runtime_that_is_an_error_not_the_installed_list(self) -> None:
        with self.assertRaises(ApiError):
            self.app.execute("modules", RUNNING)

    def test_exactly_one_list_can_be_asked_for(self) -> None:
        for flags in ({}, {"installed": True, "running": True}, {"installed": False, "running": False}, {"installed": 1}):
            with self.subTest(flags), self.assertRaises(InputError):
                self.app.execute("modules", flags)


class LoggingTests(SystemCase):
    def setUp(self) -> None:
        super().setUp()
        root = logging.getLogger()
        self.addCleanup(root.setLevel, root.level)

    def test_the_level_of_the_running_process_really_changes(self) -> None:
        self.start_runtime()
        for given, level in (("DEBUG", logging.DEBUG), (" error ", logging.ERROR)):
            self.assertEqual(self.app.execute("logging", {"level": given})["level"], given.strip().upper())
            self.assertEqual(logging.getLogger().level, level)

    def test_an_unknown_level_changes_nothing(self) -> None:
        self.start_runtime()
        before = logging.getLogger().level
        for level in ("LOUD", "", None, 10):
            with self.subTest(level=level), self.assertRaises(InputError):
                self.app.execute("logging", {"level": level})
        self.assertEqual(logging.getLogger().level, before)

    def test_without_a_runtime_there_is_no_level_to_change(self) -> None:
        with self.assertRaises(ApiError):
            self.app.execute("logging", {"level": "DEBUG"})


class DispatchTests(SystemCase):
    def test_only_commands_of_the_manifest_can_be_called(self) -> None:
        for name in ("execute", "help", "_asysten", "__init__", "nothing"):
            with self.subTest(name), self.assertRaises(InputError):
                self.app.execute(name, {})
        self.assertEqual({command["name"] for command in MANIFEST["commands"]}, set(self.app._app_service.COMMANDS))

    def test_a_command_of_another_module_goes_to_that_module(self) -> None:
        other = Mock()
        self.start_runtime(agents_manager=other)
        self.assertIs(self.app.execute("run", {"name": "mimir"}, "agents_manager"), other.execute.return_value)
        other.execute.assert_called_once_with("run", {"name": "mimir"}, "agents_manager")
        self.assertIs(self.app.help("run", module_name="agents_manager"), other.help.return_value)

    def test_a_module_that_does_not_run_is_named(self) -> None:
        self.start_runtime()
        for call in (self.app.execute, self.app.help):
            with self.assertRaisesRegex(InputError, "agents_shell"):
                call("run", {}, "agents_shell")

    def test_without_a_runtime_other_modules_are_an_error_not_an_empty_answer(self) -> None:
        with self.assertRaises(InputError):
            self.app.execute("run", {}, "agents_manager")


if __name__ == "__main__":
    unittest.main()
