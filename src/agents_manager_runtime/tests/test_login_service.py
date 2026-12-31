"""Use case: one pending login per agent, always for the right agent and provider."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager_runtime.app.enums import AgentStatus
from agents_manager_runtime.app.exceptions import AgentDataNotExists
from agents_manager_runtime.app.ports import PendingLogin
from agents_manager_runtime.app.services import ActivityService, AgentsService, LoginService

AUTH = {"model": "openai/gpt", "ready": True, "profiles": [{"id": "openai:mimir", "status": "ok"}]}


class FakeLogin(PendingLogin):
    verification_url, user_code, expires_at = "https://auth.example/device", "ABCD-12345", 2_000_000_000.0

    def __init__(self, state: str = PendingLogin.WAITING, reason: str | None = None, code: bool = True) -> None:
        self.current, self.why, self.code = state, reason, code

    @property
    def state(self) -> str:
        return self.current

    @property
    def reason(self) -> str | None:
        return self.why

    def wait_for_code(self, timeout: float) -> bool:
        return self.code and self.current == self.WAITING

    def cancel(self) -> None:
        if self.current == self.WAITING:
            self.current = self.CANCELLED


class LoginCase(unittest.TestCase):
    model = "openai/gpt"

    def setUp(self) -> None:
        self.data = MagicMock()
        self.data.get_agent_data.side_effect = lambda path: {
            "schema_version": 1, "kind": "agent-config", "name": Path(path).name, "user": "x", "model": self.model}
        self.data.get_agents_path.side_effect = lambda name: f"/data/{name}"
        self.runtime = MagicMock()
        self.logins: list[FakeLogin] = []
        self.runtime.start_login.side_effect = lambda *_: self.logins.append(self.next_login) or self.next_login
        self.runtime.auth_status.return_value = AUTH
        self.next_login = FakeLogin()
        self.service = LoginService(self.runtime, self.data)

    def reason(self, result) -> str:
        self.assertEqual(result.status, AgentStatus.LOGIN_FAILED)
        json.dumps(result.to_dict())
        return str(result.exceptions["login"])


class LoginServiceTests(LoginCase):
    def test_the_provider_of_the_model_is_used_and_the_login_belongs_to_the_agent(self) -> None:
        result = self.service.login("mimir")
        self.runtime.start_login.assert_called_once_with("mimir", "openai", "openai:mimir")
        self.assertEqual((result.status, result.user_code), (AgentStatus.LOGIN_WAITING, "ABCD-12345"))

    def test_asking_again_shows_the_same_code_and_starts_nothing(self) -> None:
        self.assertEqual(self.service.login("mimir"), self.service.login("mimir"))
        self.assertEqual(self.runtime.start_login.call_count, 1)

    def test_logins_of_different_agents_do_not_mix(self) -> None:
        self.service.login("mimir")
        self.next_login = FakeLogin()
        self.service.login("sindri")
        self.service.cancel("mimir")
        self.assertEqual([login.state for login in self.logins], ["cancelled", "waiting"])

    def test_another_provider_waits_until_the_first_login_ends(self) -> None:
        self.service.login("mimir")
        self.assertIn("--cancel", self.reason(self.service.login("mimir", "anthropic")))
        self.assertEqual(self.logins[0].state, "waiting")
        self.service.cancel("mimir")
        self.next_login = FakeLogin()
        self.assertEqual(self.service.login("mimir", "anthropic").provider, "anthropic")

    def test_a_finished_login_does_not_block_a_new_one(self) -> None:
        for state in (PendingLogin.COMPLETED, PendingLogin.FAILED, PendingLogin.CANCELLED):
            self.service.login("mimir")
            self.logins[-1].current = state
            self.next_login = FakeLogin()
        self.assertEqual(self.service.login("mimir").status, AgentStatus.LOGIN_WAITING)
        self.assertEqual(self.runtime.start_login.call_count, 4)

    def test_nothing_starts_for_an_unknown_agent_or_a_bad_provider(self) -> None:
        for provider in ("", "--agent", "a b", "OpenAI", "open/ai", "a\n", 5):
            with self.subTest(provider=provider):
                self.assertIn("nazwa dostawcy", self.reason(self.service.login("mimir", provider)))
        self.data.get_agents_path.side_effect = AgentDataNotExists("Agent nobody nie jest zainstalowany")
        self.assertIn("nobody", self.reason(self.service.login("nobody")))
        self.runtime.start_login.assert_not_called()

    def test_a_model_without_a_provider_needs_the_provider_named(self) -> None:
        self.model = "gpt"
        self.assertIn("--provider", self.reason(self.service.login("mimir")))
        self.assertEqual(self.service.login("mimir", "openai").status, AgentStatus.LOGIN_WAITING)

    def test_a_login_that_gives_no_code_is_stopped(self) -> None:
        self.next_login = FakeLogin(code=False)
        self.assertIn("nie podał kodu", self.reason(self.service.login("mimir")))
        self.assertEqual(self.logins[0].state, "cancelled")

    def test_removing_an_agent_ends_its_login_before_anything_else(self) -> None:
        removing = MagicMock()
        removing.remove.side_effect = lambda name: self.assertEqual(self.logins[0].state, "cancelled") or MagicMock()
        self.service.login("mimir")
        service = AgentsService(MagicMock(), removing, MagicMock(), MagicMock(), MagicMock(), MagicMock(), self.service,
                                ActivityService())
        service.removing_agent("mimir")
        removing.remove.assert_called_once_with("mimir")


class LoginStatusTests(LoginCase):
    def test_a_waiting_login_and_the_saved_ones_are_shown_together(self) -> None:
        self.service.login("mimir")
        result = self.service.status("mimir")
        self.assertEqual((result.status, result.user_code, result.model, result.ready, result.profiles),
                         (AgentStatus.LOGIN_WAITING, "ABCD-12345", "openai/gpt", True, AUTH["profiles"]))

    def test_a_code_confirmed_during_the_check_is_never_reported_as_finished_without_a_login(self) -> None:
        self.service.login("mimir")

        def read_just_before_the_confirmation(_name: str) -> dict:
            self.logins[0].current = PendingLogin.COMPLETED
            return {**AUTH, "ready": False}

        self.runtime.auth_status.side_effect = read_just_before_the_confirmation
        result = self.service.status("mimir")
        self.assertEqual((result.status, result.ready), (AgentStatus.LOGIN_WAITING, False))

    def test_an_old_code_is_not_shown_after_the_end(self) -> None:
        self.service.login("mimir")
        self.logins[0].current, self.logins[0].why = PendingLogin.FAILED, "kod wygasł"
        result = self.service.status("mimir")
        self.assertEqual((result.status, result.user_code, result.verification_url), (AgentStatus.LOGIN_CHECKED, None, None))
        self.assertEqual(str(result.exceptions["last_login"]), "kod wygasł")

    def test_a_silent_agent_runtime_is_an_error(self) -> None:
        self.runtime.auth_status.side_effect = RuntimeError("gateway is down")
        self.assertIn("gateway is down", self.reason(self.service.status("mimir")))

    def test_cancelling_without_a_login_says_so(self) -> None:
        self.assertEqual(self.service.cancel("mimir").status, AgentStatus.LOGIN_NOT_PENDING)

    def test_a_code_confirmed_during_the_cancelling_wins(self) -> None:
        self.service.login("mimir")
        self.logins[0].cancel = lambda: setattr(self.logins[0], "current", PendingLogin.COMPLETED)
        self.assertEqual(self.service.cancel("mimir").status, AgentStatus.LOGIN_COMPLETED)


if __name__ == "__main__":
    unittest.main()
