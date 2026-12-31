"""The console: what is checked before a command runs, and what the user gets back."""
from __future__ import annotations

import json
import os
from pathlib import Path
import unittest

from tests.console_case import ConsoleCase


class CommandChecksTests(ConsoleCase):
    def assertRefused(self, arguments: list[str], text: str, exit_code: int = 2) -> None:
        socket = self.connect_runtime()
        result = self.console.run(arguments)
        self.assertEqual((result.exit_code, result.stdout), (exit_code, ""), arguments)
        self.assertIn(text, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        socket.send.assert_not_called()

    def test_unknown_names_are_refused_before_anything_runs(self) -> None:
        self.assertRefused(["nowhere", "check-new"], "Nieznana sekcja: nowhere")
        self.assertRefused(["demo", "nothing", "--name", "a"], "Nieznana komenda w sekcji example: nothing")
        self.assertRefused(["demo", "check-new", "--unknown"], "Nieznana flaga dla check-new: --unknown")
        self.assertRefused(["demo", "check-new", "stray"], "Nieoczekiwany argument dla check-new: stray")

    def test_flags_are_checked_before_anything_runs(self) -> None:
        self.assertRefused(["demo", "check-new", "--count", "2"], "wymaga --name")
        self.assertRefused(["demo", "check-new", "--name"], "--name wymaga wartości")
        self.assertRefused(["demo", "check-new", "--name", "a", "--count", "many"], "wymagana wartość typu integer")
        self.assertRefused(["demo", "check-new", "--name", "a", "--force=true"], "nie przyjmuje wartości")
        self.assertRefused(["demo", "check-new", "--name", "a", "--label", "b"], "więcej niż raz")

    def test_a_default_does_not_replace_a_required_trigger_flag(self) -> None:
        # Otherwise `docker_remove --timeout 3` would remove without --force.
        self.assertRefused(["demo", "start", "--timeout", "3"], "wymaga --run")
        self.assertRefused(["demo", "start", "--run", "--run"], "więcej niż raz")

    def test_flags_that_exclude_each_other_are_refused_together(self) -> None:
        self.assertRefused(["demo", "choose", "--one", "--two"], "wybierz dokładnie jedną z flag: --one, --two")
        self.assertEqual(self.console.run(["demo", "choose", "--two"]).exit_code, 0)

    def test_a_command_that_does_not_exist_yet_never_reaches_the_module(self) -> None:
        self.assertRefused(["demo", "later", "--name", "a"], "nie jest jeszcze zaimplementowana", exit_code=1)

    def test_a_value_that_looks_like_an_option_stays_a_value(self) -> None:
        for arguments in (["--name", "--json"], ["--name=--help"], ["--name", "--help"], ["-n", "-p"]):
            with self.subTest(arguments):
                _, answer = self.run_json("demo", "check-new", *arguments)
                self.assertEqual(answer["flags"]["name"], arguments[-1].removeprefix("--name="))

    def test_module_flags_win_over_console_flags_of_the_same_name(self) -> None:
        result = self.console.run(["demo", "check-new", "--name", "a", "--json"])
        self.assertIs(result.data["flags"]["json"], True)

    def test_a_relative_path_belongs_to_the_directory_of_the_caller(self) -> None:
        # The command runs in a service whose working directory is not the caller's.
        previous = Path.cwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.root)
        here = Path.cwd()
        for given, expected in (("agent", here / "agent"), ("./a b", here / "a b"), ("/etc/x", Path("/etc/x"))):
            with self.subTest(given):
                _, answer = self.run_json("demo", "check-new", "-n", "a", "-p", given)
                self.assertEqual(answer["flags"]["path"], str(expected))


class AnswerTests(ConsoleCase):
    def test_flags_arrive_typed_and_with_defaults(self) -> None:
        code, answer = self.run_json("demo", "check-new", "--label", "a b", "--count", "3")
        self.assertEqual((code, answer["method"]), (0, "inspect"))
        self.assertEqual(answer["flags"], {"name": "a b", "count": 3, "force": False, "json": False})

    def test_a_failure_in_the_module_is_an_error_without_a_traceback(self) -> None:
        result = self.console.run(["demo", "explode", "--run"])
        self.assertEqual((result.exit_code, result.stdout), (1, ""))
        self.assertIn("boom", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_machine_modes_answer_errors_as_json(self) -> None:
        for mode in ("--json", "--agent"):
            result = self.console.run([mode, "nowhere"])
            self.assertEqual(json.loads(result.stdout), {"ok": False, "error": "Nieznana sekcja: nowhere", "exit_code": 2})
            self.assertEqual((result.exit_code, result.stderr), (2, ""))
        self.assertNotIn("\n ", self.console.run(["--agent", "demo"]).stdout)

    def test_an_answer_that_reports_a_failure_ends_with_an_error_code(self) -> None:
        for status in (False, "failed", "denied", "timeout", "session_busy"):
            self.connect_runtime(result={"status": status, "message": "Agent jest zajęty"})
            with self.subTest(status=status):
                result = self.console.run(["demo", "start", "--run"])
                self.assertEqual((result.exit_code, result.stdout), (1, ""))
                self.assertIn("Agent jest zajęty", result.stderr)
                code, answer = self.run_json("demo", "start", "--run")
                self.assertEqual((code, answer["status"]), (1, status), "machines read the answer from stdout")

    def test_other_answers_are_a_success(self) -> None:
        for answer in ({"status": True}, {"status": "completed"}, {"message": "ok"}, {}, None, ["failed"], "failed"):
            self.connect_runtime(result=answer)
            with self.subTest(answer=answer):
                self.assertEqual(self.console.run(["demo", "start", "--run"]).exit_code, 0)

    def test_help_runs_nothing_and_asks_for_no_required_flag(self) -> None:
        module = self.console.dispatcher.loader.load(self.console.catalog.modules["example"])
        for arguments in (["demo"], ["demo", "check-new"], ["demo", "check-new", "--help"], ["demo", "later", "-h"],
                          ["demo", "choose", "--help"]):
            with self.subTest(arguments):
                self.assertEqual(self.console.run(arguments).exit_code, 0)
        self.assertEqual(module.calls, 0)


if __name__ == "__main__":
    unittest.main()
