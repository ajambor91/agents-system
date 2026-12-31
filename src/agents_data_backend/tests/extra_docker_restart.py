"""Less important docker_restart cases: unusual container states and flag values."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_data_backend.app.commands.command import Command
from agents_data_backend.docker.constants import DEFAULT_STOP_TIMEOUT_SECONDS
from agents_data_backend.tests import test_docker_restart as restart


class ContainerStateTests(restart.RestartCase):
    def test_paused_and_restarting_containers_are_stopped_before_the_start(self) -> None:
        for state in ("paused", "restarting"):
            with self.subTest(state):
                self.events.clear()
                self.container("alpha").set_state(state)
                self.assertEqual(self.manager.restart(["alpha"])["restarted"], ["alpha"])
                self.assertEqual(self.events, [("stop", "alpha"), ("start", "alpha")])

    def test_stopped_and_never_started_containers_are_only_started(self) -> None:
        for state in ("exited", "created", "dead"):
            with self.subTest(state):
                self.events.clear()
                self.container("alpha").set_state(state)
                result = self.manager.restart(["alpha"])
                self.assertEqual((result["restarted"], result["started"]), ([], ["alpha"]))
                self.assertEqual(self.events, [("start", "alpha")])

    def test_a_container_with_an_outdated_definition_is_restarted_as_it_is(self) -> None:
        self.compose_path.write_text(self.compose_text.replace("MODE=one", "MODE=two"))
        before = self.container("beta").id
        self.assertEqual(self.manager.restart()["restarted"], ["alpha", "beta"])
        self.assertEqual(self.container("beta").id, before)

    def test_the_stop_timeout_reaches_docker_also_when_it_is_zero(self) -> None:
        for given, expected in ((None, DEFAULT_STOP_TIMEOUT_SECONDS), (0, 0), (7, 7)):
            with self.subTest(given=given):
                container = self.container("alpha")
                container.set_state("running", "healthy")
                container.stop = Mock(side_effect=lambda **_: container.set_state("exited"))
                self.manager.restart(["alpha"], timeout=given)
                self.assertEqual(container.stop.call_args.kwargs["timeout"], expected)

    def test_repeating_a_name_restarts_it_once(self) -> None:
        self.manager.restart(["alpha", "alpha"])
        self.assertEqual(self.events, [("stop", "alpha"), ("start", "alpha")])


class ListFlagTests(unittest.TestCase):
    def test_names_are_trimmed_and_kept_once_in_order(self) -> None:
        self.assertEqual(Command.list_flag({"service": " b , a,b"}, "service"), ["b", "a"])
        self.assertIsNone(Command.list_flag({}, "service"))
        self.assertIsNone(Command.list_flag({"service": None}, "service"))


if __name__ == "__main__":
    unittest.main()
