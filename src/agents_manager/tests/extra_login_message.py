"""Wording of login answers, also for incomplete data."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agents_manager.app.services.login_message import LoginMessage


class LoginMessageTests(unittest.TestCase):
    def test_each_state_has_its_own_sentence(self) -> None:
        for status, text in (("login_completed", "jest zalogowany do dostawcy openai"), ("login_cancelled", "Przerwano"),
                             ("login_not_pending", "nie czeka na kod")):
            self.assertIn(text, LoginMessage.text("mimir", {"status": status, "provider": "openai"}))

    def test_status_lists_the_logins_and_says_whether_one_can_be_used(self) -> None:
        details = {"status": "login_checked", "model": "openai/gpt", "ready": False, "profiles": [
            {"id": "openai:mimir", "status": "ok", "expires_at": "2030-02-03T10:00:00+01:00", "paused_until": None},
            {"id": "openai:old", "status": "expired", "expires_at": None, "paused_until": "2030-02-04T11:30:00+01:00"}]}
        lines = LoginMessage.text("mimir", details).splitlines()
        self.assertEqual(lines, ["Model: openai/gpt. Logowanie: brak logowania, którego można teraz użyć.",
                                 "  - openai:mimir: ok, ważne do 2030-02-03 10:00",
                                 "  - openai:old: expired, wstrzymane do 2030-02-04 11:30"])
        self.assertIn("gotowe do użycia", LoginMessage.text("mimir", {**details, "ready": True}))

    def test_an_agent_without_a_model_and_logins(self) -> None:
        self.assertEqual(LoginMessage.text("mimir", {"status": "login_checked", "model": "", "ready": False, "profiles": []}),
                         "Model: nieustawiony. Logowanie: brak logowania, którego można teraz użyć.")

    def test_the_reason_of_the_last_failure_is_added(self) -> None:
        text = LoginMessage.text("mimir", {"status": "login_checked", "model": "a/b", "ready": True,
                                           "exceptions": {"last_login": "kod wygasł"}})
        self.assertTrue(text.endswith("Ostatnie logowanie nie powiodło się: kod wygasł"))

    def test_unknown_and_empty_answers_are_failures_with_a_reason(self) -> None:
        for details in ({}, {"status": "something_new"}, {"status": "login_failed", "exceptions": None}):
            self.assertEqual(LoginMessage.text("mimir", details), "Logowanie agenta mimir nie powiodło się: nieznany powód")

    def test_times_of_today_are_short_and_unreadable_ones_are_kept(self) -> None:
        self.assertRegex(LoginMessage._time(datetime.now().astimezone().isoformat()), r"^\d\d:\d\d$")
        self.assertEqual((LoginMessage._time("soon"), LoginMessage._time(None)), ("soon", "None"))


if __name__ == "__main__":
    unittest.main()
