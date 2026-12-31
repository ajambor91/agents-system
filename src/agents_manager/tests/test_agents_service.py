"""asystem agents: every command reaches an existing method of the manager runtime, or is refused."""
from __future__ import annotations

import inspect
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager.app.services.app_service import AppService
from agents_manager_runtime.app.application import Application

MANIFEST = json.loads((SRC / "agents_manager/resources/agents_manager.module.json").read_text())
COMMANDS = {command["name"]: command for command in MANIFEST["commands"]}
FLAGS = {"name": "mimir", "path": "/agents/mimir", "message": "hi", "force": True, "verbose": True}


class ClientCase(unittest.TestCase):
    def setUp(self) -> None:
        with patch("agents_manager.app.services.app_service.Socket") as socket:
            self.service = AppService(Mock())
        self.socket = socket.return_value
        self.answer(result={"status": "done", "successful": True, "details": {}})

    def answer(self, **response) -> None:
        self.socket.send.return_value = SimpleNamespace(**{"successful": True, "result": None, "error": None, **response})


class CommandTests(ClientCase):
    def test_implemented_commands_are_exactly_the_ones_the_client_runs(self) -> None:
        implemented = {command.get("method") or name for name, command in COMMANDS.items()
                       if command["implementation_status"] == "implemented"}
        self.assertEqual(implemented, set(AppService.COMMANDS))

    def test_each_command_calls_a_runtime_method_with_arguments_it_takes(self) -> None:
        for name, command in COMMANDS.items():
            if command["implementation_status"] != "implemented":
                continue
            with self.subTest(name):
                self.socket.send.reset_mock()
                flags = {flag["name"]: FLAGS[flag["name"]] for flag in command["flags"] if flag["name"] in FLAGS}
                self.assertIs(self.service.exec(command.get("method") or name, flags)["status"], True)
                call = self.socket.send.call_args.kwargs
                method = getattr(Application, call["method_name"])
                inspect.signature(method).bind(None, **call["kwargs"])
                # The client gives up first, so the user sees a timeout and not a broken connection.
                self.assertLess(call["timeout"], command["timeout_seconds"])

    def test_only_commands_can_be_called_by_name(self) -> None:
        for name in ("exec", "connect_agents_runtime", "_agent_name", "__init__", "update", "nothing", ""):
            with self.subTest(name):
                answer = self.service.exec(name, dict(FLAGS))
                self.assertIs(answer["status"], False)
                self.assertIn("Nieznana komenda", answer["details"])
        self.socket.send.assert_not_called()

    def test_a_command_without_what_it_needs_sends_nothing(self) -> None:
        for name, flags in (("delete", {}), ("delete", {"name": " "}), ("delete", None), ("run", {"name": "mimir"}),
                            ("run", {"message": "hi"}), ("run", {"name": "mimir", "message": ""}), ("install", {"name": "mimir"}),
                            ("login", {"name": 3}), ("login", {"name": "mimir", "cancel": True, "provider": "openai"})):
            with self.subTest(name, flags=flags):
                self.assertIs(self.service.exec(name, flags)["status"], False)
        self.socket.send.assert_not_called()

    def test_a_failed_request_and_a_missing_runtime_are_answers_not_exceptions(self) -> None:
        self.answer(successful=False, error={"message": "boom"})
        self.assertEqual(self.service.exec("delete", {"name": "mimir"}),
                         {"status": False, "message": "boom", "result": None, "details": {"message": "boom"}})
        self.socket.send.side_effect = ConnectionError("no socket")
        self.assertEqual(self.service.exec("delete", {"name": "mimir"}), {"status": False, "message": "no socket", "details": "no socket"})


class LoginCommandTests(ClientCase):
    WAITING = {"status": "Agent login waits for the code", "successful": True, "details": {
        "status": "login_waiting", "provider": "openai", "verification_url": "https://auth.example/device",
        "user_code": "ABCD-12345", "expires_at": "2030-01-01T10:00:00+01:00"}}

    def test_the_user_is_told_where_to_enter_which_code(self) -> None:
        self.answer(result=self.WAITING)
        answer = self.service.exec("login", {"name": "mimir"})
        self.socket.send.assert_called_once_with(method_name="login_agent", timeout=110,
                                                 kwargs={"agent_name": "mimir", "provider": None, "cancel": False})
        for part in ("https://auth.example/device", "ABCD-12345", "login-status -n mimir", "--cancel"):
            self.assertIn(part, answer["message"])
        self.assertEqual(answer["result"], self.WAITING)

    def test_the_code_never_reaches_the_journal(self) -> None:
        self.answer(result=self.WAITING)
        with self.assertLogs("agents_manager", "DEBUG") as logs:
            self.service.exec("login", {"name": "mimir"})
        self.assertNotIn("ABCD-12345", "\n".join(logs.output))

    def test_a_failed_login_tells_the_reason(self) -> None:
        self.answer(result={"status": "Agent login failed", "successful": False, "details": {
            "status": "login_failed", "exceptions": {"login": "Agent mimir nie jest zainstalowany"}}})
        answer = self.service.exec("login", {"name": "mimir"})
        self.assertIn("nie jest zainstalowany", answer["message"])
        self.assertIs(answer["status"], False)


class ResultMessageTests(ClientCase):
    def said(self, command: str, successful: bool, **details) -> tuple[bool, str]:
        self.answer(result={"status": "-", "successful": successful, "details": details})
        answer = self.service.exec(command, dict(FLAGS))
        self.assertEqual(answer["result"]["details"], details, "machines keep the whole result")
        return answer["status"], answer["message"]

    def test_a_turn_answers_with_the_words_of_the_agent(self) -> None:
        self.assertEqual(self.said("run", True, name="mimir", message="Witaj {name}!"), (True, "Witaj {name}!"))

    def test_every_command_says_whether_it_did_its_work(self) -> None:
        for command in ("install", "delete", "apply_shell", "apply_personality", "apply_tools"):
            with self.subTest(command):
                status, message = self.said(command, True, name="mimir")
                self.assertTrue(status and "mimir" in message)
        for command in ("install", "delete", "run", "apply_shell", "apply_personality", "apply_tools"):
            with self.subTest(command, failed=True):
                status, message = self.said(command, False, name="mimir", exceptions={"step": "boom"})
                self.assertIs(status, False)
                self.assertTrue("mimir" in message and message.endswith(": boom"), message)

    def test_a_failed_installation_tells_about_the_clean_up(self) -> None:
        message = self.said("install", False, name="mimir", status="cleaning_error", exceptions={"installation": "boom"})[1]
        self.assertIn("sprawdź, co zostało", message)
        self.assertIn("nieznany powód", self.said("install", False, name=None, exceptions=None)[1])

    def test_leftovers_put_aside_are_named(self) -> None:
        self.assertIn("/home/mimir.old", self.said("install", True, name="mimir", moved_aside=["/home/mimir.old"])[1])

    def test_an_agent_without_the_shell_is_named_so(self) -> None:
        for command in ("install", "apply_shell", "apply_tools"):
            with self.subTest(command):
                self.assertIn('"shell_access": true', self.said(command, True, name="mimir", shell_access=False)[1])
                self.assertNotIn("shell_access", self.said(command, True, name="mimir", shell_access=True)[1])
                self.assertNotIn("shell_access", self.said(command, True, name="mimir", shell_access=None)[1])

    def test_a_busy_agent_is_a_refusal_with_the_reason_only(self) -> None:
        for command in ("run", "delete", "login", "install"):
            with self.subTest(command):
                self.assertEqual(self.said(command, False, status="agent_busy", exceptions={"activity": "Trwa tura"}),
                                 (False, "Trwa tura"))

    def test_an_answer_that_does_not_say_it_succeeded_is_a_failure(self) -> None:
        for result in (None, {}, {"status": "Agent was running", "details": None}, "text"):
            with self.subTest(result=result):
                self.answer(result=result)
                self.assertIs(self.service.exec("run", dict(FLAGS))["status"], False)

    def test_the_reason_is_taken_out_of_a_protocol_error(self) -> None:
        self.answer(successful=False, error={"code": "ACTION_FAILED", "message": "Action failed: run_agent",
                                             "details": {"exception": "ValueError", "message": "zły format"}})
        self.assertEqual(self.service.exec("run", dict(FLAGS))["message"], "zły format")


if __name__ == "__main__":
    unittest.main()
