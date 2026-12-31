"""Start of the console: configuration, loading a module package, errors shown to the user."""
from __future__ import annotations

import importlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agents_system_cli.app import Console
from agents_system_cli.app.exceptions import ApiError
from agents_system_cli.app.models import ApiResult
from agents_system_cli.app.services import ModuleLoader
from lib.unix_socket.exceptions import UnixSocketConnectionException

ROOT = Path(__file__).resolve().parents[1]
CONSOLE = "agents_system_cli.app.console"


class EntrypointTests(unittest.TestCase):
    def test_the_application_gets_the_configuration_and_the_arguments(self) -> None:
        with patch(f"{CONSOLE}.get_config", return_value="configuration"), patch(f"{CONSOLE}.AgentsSystemCLI") as application:
            application.return_value.run.return_value = ApiResult(stdout="menu\n")
            self.assertEqual(Console.execute(["agents"]).stdout, "menu\n")
        application.assert_called_once_with("configuration")
        application.return_value.run.assert_called_once_with(["agents"])

    def test_a_socket_the_user_may_not_open_is_a_message_not_a_traceback(self) -> None:
        with patch(f"{CONSOLE}.configure_logging"), patch(f"{CONSOLE}.get_config"), patch("sys.stderr") as stderr, \
                patch(f"{CONSOLE}.AgentsSystemCLI", side_effect=UnixSocketConnectionException("Permission denied")):
            self.assertEqual(Console.main(["agents"]), 1)
        self.assertIn("Permission denied", stderr.write.call_args_list[0].args[0])


class ModuleLoaderTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.configuration = object()
        self.loader = ModuleLoader(self.configuration)
        self.section = SimpleNamespace(absolute_module_path=str(self.directory), module_name="example")

    def test_the_module_may_import_its_own_files_and_is_loaded_once(self) -> None:
        (self.directory / "helper.py").write_text("def create(config):\n    return [config]\n")
        (self.directory / "__main__.py").write_text(
            "from .helper import create\ndef get_main_app(config):\n    return create(config)\n")
        instance = self.loader.load(self.section)
        self.assertIs(instance[0], self.configuration)
        self.assertIs(self.loader.load(self.section), instance)

    def test_a_module_that_cannot_be_loaded_is_named(self) -> None:
        for source in (None, "raise RuntimeError('broken')", "get_main_app = 3", "def broken(:"):
            with self.subTest(source=source):
                if source is not None:
                    (self.directory / "__main__.py").write_text(source)
                with self.assertLogs("agents_system_cli", "ERROR"), self.assertRaisesRegex(ApiError, "example"):
                    self.loader.load(self.section)

    def test_every_module_of_the_console_can_be_imported(self) -> None:
        for path in (ROOT / "src/agents_system_cli").rglob("*.py"):
            parts = list(path.relative_to(ROOT / "src").with_suffix("").parts)
            if parts[-1] == "__init__":
                parts.pop()
            with self.subTest(".".join(parts)):
                importlib.import_module(".".join(parts))


if __name__ == "__main__":
    unittest.main()
