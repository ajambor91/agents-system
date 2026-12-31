"""docker_restart: order, selection, and what stays running when something fails."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_data_backend.app.application import DataBackendApplication
from agents_data_backend.docker.constants import LABEL_PREFIX
from agents_data_backend.tests import test_docker_stack as stack
from agents_data_backend.tests.test_application import MANIFEST, Configuration


class RestartCase(stack.StackTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.manager.run()
        self.client.containers.events.clear()

    @property
    def events(self) -> list[tuple[str, str]]:
        return self.client.containers.events

    def states(self) -> dict[str, str]:
        return {name: container.status for name, container in self.client.containers.items.items()}


class RestartTests(RestartCase):
    def test_dependents_stop_first_and_dependencies_start_first(self) -> None:
        result = self.manager.restart()
        self.assertEqual(self.events, [("stop", "beta"), ("stop", "alpha"), ("start", "alpha"), ("start", "beta")])
        self.assertEqual((result["restarted"], result["started"], result["failed"]), (["alpha", "beta"], [], {}))
        self.assertEqual(result["health"]["overall"], "healthy")

    def test_only_the_named_service_is_touched(self) -> None:
        self.assertEqual(self.manager.restart(["alpha"])["restarted"], ["alpha"])
        self.assertEqual(self.events, [("stop", "alpha"), ("start", "alpha")])

    def test_an_unusable_name_stops_nothing(self) -> None:
        self.container("beta").attrs["Config"]["Labels"] = {}  # somebody else's container of the same name
        for services, error in ((["alpha", "gamma"], LookupError), (["alpha", "beta"], PermissionError)):
            with self.subTest(services), self.assertRaises(error):
                self.manager.restart(services)
        self.assertEqual(self.events, [])

    def test_a_service_without_a_container_is_refused_and_not_created(self) -> None:
        self.container("beta").remove()
        self.events.clear()
        with self.assertRaisesRegex(LookupError, "docker_up"):
            self.manager.restart(["beta"])
        self.assertEqual(self.manager.restart()["restarted"], ["alpha"])
        self.assertNotIn("beta", self.states())

    def test_a_foreign_container_is_never_touched(self) -> None:
        self.container("beta").attrs["Config"]["Labels"] = {f"{LABEL_PREFIX}.app_name": "other"}
        self.assertEqual(self.manager.restart()["restarted"], ["alpha"])
        self.assertNotIn("beta", {name for _, name in self.events})

    def test_a_service_that_could_not_start_again_is_not_stopped(self) -> None:
        self.container("alpha").set_state("exited")
        with self.assertRaisesRegex(RuntimeError, "--service alpha,beta"):
            self.manager.restart(["beta"])
        self.assertEqual((self.events, self.states()["beta"]), ([], "running"))
        self.assertEqual(self.manager.restart(["beta", "alpha"])["failed"], {})

    def test_a_container_that_cannot_be_stopped_does_not_keep_the_others_down(self) -> None:
        self.container("beta").stop = Mock(side_effect=RuntimeError("device busy"))
        result = self.manager.restart()
        self.assertEqual(result["restarted"], ["alpha"])
        self.assertEqual(result["failed"], {"beta": "device busy"})
        self.assertEqual(self.states(), {"alpha": "running", "beta": "running"})

    def test_a_dependent_of_a_container_that_does_not_start_is_reported_too(self) -> None:
        self.container("alpha").start = Mock(side_effect=RuntimeError("no such image"))
        result = self.manager.restart()
        self.assertEqual(result["failed"], {"alpha": "no such image", "beta": "dependency 'alpha' failed"})
        self.assertEqual((result["restarted"], result["started"]), ([], []))
        self.assertNotEqual(result["health"]["overall"], "healthy")

    def test_a_dependency_that_stays_unhealthy_is_waited_for_only_so_long(self) -> None:
        alpha = self.container("alpha")
        alpha.start = lambda **_: alpha.set_state("running", "starting")
        with patch("agents_data_backend.docker.deploy_service.time.sleep") as sleep:
            result = self.manager.restart(health_timeout=0)
        self.assertIn("healthy within 0s", result["failed"]["beta"])
        sleep.assert_not_called()


class RestartCommandTests(RestartCase):
    def setUp(self) -> None:
        super().setUp()
        self.app = DataBackendApplication(Configuration(), MANIFEST)

    def test_the_command_restarts_and_reports(self) -> None:
        result = self.app.execute("docker_restart", {"run": True, "service": "alpha, beta", "timeout": 3})
        self.assertEqual(result["restarted"], ["alpha", "beta"])

    def test_a_malformed_list_of_services_stops_nothing(self) -> None:
        # "--service alpha," must not turn into "every service".
        for value in ("", " ", "alpha,", ",", "alpha,,beta", ["alpha"], 5):
            with self.subTest(value=value):
                self.assertEqual(self.app.execute("docker_restart", {"service": value})["error"], "ValueError")
        self.assertEqual(self.events, [])


if __name__ == "__main__":
    unittest.main()
