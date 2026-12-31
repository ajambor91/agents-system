"""The console menu says whether the runtime works; machine output never carries that banner."""
from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from tests.console_case import ConsoleCase


class RuntimeStatusTests(ConsoleCase):
    def menu(self, *arguments: str, terminal: bool = True, environment: dict | None = None) -> str:
        with patch("sys.stdout.isatty", return_value=terminal), patch.dict("os.environ", environment or {}, clear=True):
            return self.console.run(arguments).stdout

    def test_local_mode_is_red_and_a_connected_runtime_green(self) -> None:
        self.assertTrue(self.menu().startswith("\033[31m●\033[0m runtime: \033[31mniedostępny\033[0m"))
        self.connect_runtime()
        self.assertTrue(self.menu().startswith("\033[32m●\033[0m runtime: \033[32mpołączony\033[0m"))

    def test_an_unhealthy_runtime_is_not_called_connected(self) -> None:
        self.connect_runtime().is_healthy.return_value = False
        self.assertIn("niedostępny", self.menu("--human-raw"))

    def test_colors_only_in_a_terminal_that_wants_them(self) -> None:
        for options in ({"terminal": False}, {"environment": {"NO_COLOR": "1"}}):
            self.assertNotIn("\033[", self.menu(**options))
        self.assertNotIn("\033[", self.menu("--human-raw"))

    def test_machine_output_and_command_results_have_no_banner(self) -> None:
        for mode in ("--json", "--agent"):
            self.assertEqual(json.loads(self.menu(mode))["path"], [])
        self.assertNotIn("runtime:", self.menu("demo", "check-new", "-n", "a"))


if __name__ == "__main__":
    unittest.main()
