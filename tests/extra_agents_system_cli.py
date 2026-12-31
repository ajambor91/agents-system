"""Less important console cases: wording, output modes, interruption."""
from __future__ import annotations

import json
import unittest
from unittest.mock import Mock, patch

from agents_system_cli.app import Console
from agents_system_cli.app.models import ApiResult
from tests.console_case import ConsoleCase


class ConsoleDetailsTests(ConsoleCase):
    def test_only_one_output_mode(self) -> None:
        result = self.console.run(["--json", "--agent", "demo"])
        self.assertEqual(result.exit_code, 2)
        self.assertIn("jeden tryb", result.stderr)

    def test_help_marks_commands_that_do_not_work_yet(self) -> None:
        lines = self.console.run(["--human-raw", "demo"]).stdout.splitlines()
        self.assertIn("  later (jeszcze nie działa)", lines)
        self.assertIn("  check-new", lines)

    def test_a_module_answers_to_its_section_and_to_its_own_name(self) -> None:
        self.assertEqual(self.run_json("demo", "check-new", "-n", "a"), self.run_json("example", "check-new", "-n", "a"))

    def test_an_empty_path_is_refused_and_an_empty_text_is_not(self) -> None:
        self.assertEqual(self.console.run(["demo", "check-new", "-n", "a", "--path="]).exit_code, 2)
        self.assertEqual(self.run_json("demo", "check-new", "--name=")[1]["flags"]["name"], "")

    def test_equals_signs_inside_a_value_are_kept(self) -> None:
        self.assertEqual(self.run_json("demo", "check-new", "--name=a=b=c")[1]["flags"]["name"], "a=b=c")

    def test_interruption_by_the_user_has_its_own_exit_code(self) -> None:
        self.console.dispatcher = Mock()
        self.console.dispatcher.dispatch.side_effect = KeyboardInterrupt
        result = self.console.run(["demo", "check-new", "-n", "a"])
        self.assertEqual(result.exit_code, 130)
        self.assertIn("przerwano", result.stderr)

    def test_a_message_in_the_answer_is_shown_as_text_and_kept_in_json(self) -> None:
        answer = {"message": "Zażółć\ngęślą", "result": 1}
        self.connect_runtime(result=answer)
        self.assertEqual(self.console.run(["demo", "check-new", "-n", "a"]).stdout, "Zażółć\ngęślą\n")
        self.assertEqual(self.run_json("demo", "check-new", "-n", "a")[1], answer)

    def test_any_json_value_can_be_an_answer(self) -> None:
        for value, shown in ((None, ""), ("text", "text\n"), ([1, "ą"], '[1, "ą"]\n'), (False, "false\n"), (0, "0\n")):
            with self.subTest(value=value):
                self.connect_runtime(result=value)
                self.assertEqual(self.console.run(["demo", "check-new", "-n", "a"]).stdout, shown)
                self.assertEqual(self.run_json("demo", "check-new", "-n", "a"), (0, value))

    def test_emit_separates_the_streams_and_returns_the_exit_code(self) -> None:
        with patch("sys.stdout") as stdout, patch("sys.stderr") as stderr:
            self.assertEqual(Console.emit(ApiResult(exit_code=3, stdout="out", stderr="err")), 3)
        self.assertEqual("".join(call.args[0] for call in stdout.write.call_args_list), "out")
        self.assertEqual("".join(call.args[0] for call in stderr.write.call_args_list), "err")

    def test_agent_menu_is_one_line_of_json(self) -> None:
        output = self.console.run(["--agent"]).stdout
        self.assertEqual(output.count("\n"), 1)
        self.assertEqual(json.loads(output)["sections"][0]["name"], "demo")


if __name__ == "__main__":
    unittest.main()
