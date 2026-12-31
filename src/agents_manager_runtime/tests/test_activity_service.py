"""What may run at the same time in the manager runtime, and what is refused at once."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agents_manager_runtime.app.exceptions import AgentBusyError
from agents_manager_runtime.app.services import ActivityService


class ActivityServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.activity = ActivityService()

    def assertRefused(self, admission, *parts: str) -> None:
        with self.assertRaises(AgentBusyError) as raised:
            with admission:
                self.fail("admitted")
        for part in parts:
            self.assertIn(part, str(raised.exception))

    def assertIdle(self) -> None:
        with self.activity.change("instalacja") as claim:
            claim("mimir")
            claim("sindri")

    def test_turns_of_different_agents_run_together(self) -> None:
        with self.activity.turn("mimir"), self.activity.turn("sindri"):
            self.assertRefused(self.activity.turn("mimir"), "mimir jest zajęty", "tura")

    def test_a_working_agent_is_not_changed_but_another_one_is(self) -> None:
        with self.activity.turn("mimir"):
            self.assertRefused(self.activity.change("usuwanie", "mimir"), "mimir jest zajęty", "tura")
            with self.activity.change("usuwanie", "sindri"):
                pass
        self.assertIdle()

    def test_an_agent_being_changed_neither_works_nor_logs_in(self) -> None:
        with self.activity.change("usuwanie", "mimir"):
            self.assertRefused(self.activity.turn("mimir"), "usuwanie")
            self.assertRefused(self.activity.login("mimir"), "usuwanie")
            with self.activity.turn("sindri"), self.activity.login("sindri"):
                pass
        self.assertIdle()

    def test_changes_run_one_at_a_time(self) -> None:
        with self.activity.change("usuwanie", "mimir"):
            self.assertRefused(self.activity.change("instalacja"), "usuwanie agenta mimir")
            self.assertRefused(self.activity.change("zmiana powłoki", "sindri"), "pojedynczo")

    def test_an_installation_claims_its_agent_once_the_name_is_known(self) -> None:
        with self.activity.turn("mimir"), self.activity.change("instalacja") as claim:
            with self.assertRaises(AgentBusyError):
                claim("mimir")
            claim("sindri")
            self.assertRefused(self.activity.turn("sindri"), "instalacja")
        self.assertIdle()

    def test_a_login_goes_on_during_a_turn_and_may_be_repeated(self) -> None:
        with self.activity.turn("mimir"), self.activity.login("mimir"), self.activity.login("mimir"):
            pass
        with self.activity.login("mimir"):
            self.assertRefused(self.activity.change("usuwanie", "mimir"), "logowanie")
            with self.activity.turn("mimir"):
                pass

    def test_failed_work_does_not_leave_the_agent_busy(self) -> None:
        for admission in (self.activity.turn, self.activity.login, lambda name: self.activity.change("usuwanie", name)):
            with self.assertRaises(ValueError), admission("mimir"):
                raise ValueError("boom")
        self.assertIdle()

    def test_there_is_a_limit_of_turns_and_it_is_freed(self) -> None:
        turns = [self.activity.turn(f"agent{number}") for number in range(ActivityService.MAX_TURNS)]
        for turn in turns:
            turn.__enter__()
        self.assertRefused(self.activity.turn("one-more"), str(ActivityService.MAX_TURNS))
        turns.pop().__exit__(None, None, None)
        with self.activity.turn("one-more"):
            pass
        for turn in turns:
            turn.__exit__(None, None, None)
        self.assertIdle()


if __name__ == "__main__":
    unittest.main()
