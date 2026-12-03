"""Generic Docker stack management: compose file -> Docker, ownership by labels."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import PropertyMock, patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_data_backend.docker import DockerManager, Transport
from agents_data_backend.docker.candidates_state import CandidatesState
from agents_data_backend.docker.class_builder import ClassBuilder
from agents_data_backend.docker.compose_state import ComposeState
from agents_data_backend.docker.constants import LABEL_PREFIX
from agents_data_backend.docker.enums import LabelStatus, UnitKind
from agents_data_backend.docker.helpers import LabelsHelper
from agents_data_backend.docker.labels_service import LabelsService
from agents_data_backend.docker.stack_manager import StackManager
from agents_data_backend.docker.strategies import ContainerDeployStrategy
from agents_data_backend.tests.fake_docker import FakeDockerClient

COMPOSE = textwrap.dedent("""
    services:
      beta:
        build:
          context: .
          dockerfile: beta/Dockerfile
        depends_on:
          alpha:
            condition: service_healthy
        environment:
          - MODE=one
        ports:
          - "8080:80"
        networks:
          - net
      alpha:
        image: example/alpha:1
        healthcheck:
          test: ["CMD", "true"]
          interval: 1m30s
        restart: unless-stopped
        volumes:
          - data:/data
        networks:
          - net
    volumes:
      data:
    networks:
      net:
        driver: bridge
""")


def reset_singletons() -> None:
    ComposeState._instance = None
    CandidatesState._instance = None
    for attribute in ("_candidates", "_compose", "_docker_states", "_docker_units"):
        setattr(ClassBuilder, attribute, None)
    Transport._configuration = None


class StackTestCase(unittest.TestCase):
    compose_text = COMPOSE

    def setUp(self) -> None:
        reset_singletons()
        self.addCleanup(reset_singletons)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.compose_path = Path(self.tmp.name) / "docker-compose.yml"
        self.compose_path.write_text(self.compose_text)
        self.client = FakeDockerClient()
        for patcher in (
            patch("docker.from_env", return_value=self.client),
            patch.object(StackManager, "docker_compose_file", new_callable=PropertyMock,
                         return_value=str(self.compose_path)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        Transport.set_configuration(object())
        self.manager = DockerManager()

    def container(self, name: str):
        return self.client.containers.items[name]


class LabelsTests(unittest.TestCase):
    def test_hashkey_depends_on_definition_not_on_dates(self) -> None:
        first = LabelsHelper.create_label_from(app_name="a", kind="container", service_name="s",
                                               definition={"x": 1}, created_at="2020-01-01T00:00:00")
        second = LabelsHelper.create_label_from(app_name="a", kind="container", service_name="s",
                                                definition={"x": 1})
        changed = LabelsHelper.create_label_from(app_name="a", kind="container", service_name="s",
                                                 definition={"x": 2})
        self.assertEqual(first.hashkey, second.hashkey)
        self.assertNotEqual(first.hashkey, changed.hashkey)

    def test_classify(self) -> None:
        labels = LabelsService("app")
        expected = labels.label_for(UnitKind.CONTAINER, "svc", {"x": 1})
        self.assertIs(labels.classify(expected.to_docker_labels(), expected), LabelStatus.MANAGED)
        newer = labels.label_for(UnitKind.CONTAINER, "svc", {"x": 2})
        self.assertIs(labels.classify(expected.to_docker_labels(), newer), LabelStatus.DRIFTED)
        self.assertIs(labels.classify({}, expected), LabelStatus.FOREIGN)
        other = LabelsService("other").label_for(UnitKind.CONTAINER, "svc", {"x": 1})
        self.assertIs(labels.classify(other.to_docker_labels(), expected), LabelStatus.FOREIGN)

    def test_duration_parser(self) -> None:
        self.assertEqual(ContainerDeployStrategy.duration_ns("1m30s"), 90_000_000_000)
        with self.assertRaises(ValueError):
            ContainerDeployStrategy.duration_ns("10 seconds")


class StackLifecycleTests(StackTestCase):
    def test_status_on_empty_docker_reports_everything_missing(self) -> None:
        status = self.manager.status()
        self.assertEqual(status["health"]["overall"], "down")
        missing = {u["key"] for kind in status["plan"]["to_create"].values() for u in kind}
        self.assertEqual(missing, {"alpha", "beta", "data", "net"})

    def test_run_creates_everything_in_dependency_order_and_is_idempotent(self) -> None:
        result = self.manager.run()

        self.assertEqual(result["created"]["volume"], ["data"])
        self.assertEqual(result["created"]["network"], ["net"])
        self.assertEqual(result["created"]["container"], ["alpha", "beta"])
        self.assertEqual(result["started"], ["alpha", "beta"])
        self.assertEqual(result["health"]["overall"], "healthy")
        self.assertEqual(self.client.images.pulls, ["example/alpha:1"])
        self.assertEqual(self.client.images.builds[0]["dockerfile"], "beta/Dockerfile")
        self.assertEqual(self.client.images.builds[0]["path"], str(self.compose_path.parent))

        beta = self.container("beta").kwargs
        self.assertEqual(beta["environment"], {"MODE": "one"})
        self.assertEqual(beta["ports"], {"80/tcp": 8080})
        self.assertEqual(self.container("beta").networks, {"net": ["beta"]})
        alpha = self.container("alpha").kwargs
        self.assertEqual(alpha["restart_policy"], {"Name": "unless-stopped"})
        self.assertEqual(alpha["mounts"][0]["Source"], "data")
        self.assertIn(f"{LABEL_PREFIX}.hashkey", alpha["labels"])

        again = self.manager.run()
        self.assertEqual(again["created"], {kind.value: [] for kind in UnitKind})
        self.assertEqual(again["started"], [])

    def test_run_restarts_stopped_managed_container(self) -> None:
        self.manager.run()
        self.container("beta").set_state("exited", exit_code=1)
        self.assertEqual(self.manager.status()["health"]["overall"], "degraded")
        self.assertEqual(self.manager.run()["started"], ["beta"])

    def test_foreign_container_is_reported_and_never_touched(self) -> None:
        foreign = self.client.containers.add_foreign("alpha", status="exited")
        result = self.manager.run()

        self.assertEqual([c["key"] for c in result["conflicts"]], ["alpha"])
        self.assertIs(self.container("alpha"), foreign)
        self.assertEqual(foreign.status, "exited")
        self.assertNotIn(("start", "alpha"), self.client.containers.events)
        self.assertIn("alpha", result["failed"]["beta"])
        self.assertEqual(result["started"], [])

        self.manager.remove()
        self.assertIn("alpha", self.client.containers.items)

    def test_drift_is_reported_and_recreated_only_on_request(self) -> None:
        self.manager.run()
        self.compose_path.write_text(COMPOSE.replace("MODE=one", "MODE=two"))

        result = self.manager.run()
        self.assertEqual([u["key"] for u in result["drifted"] if u["kind"] == "container"], ["beta"])
        self.assertEqual(self.container("beta").kwargs["environment"], {"MODE": "one"})

        result = self.manager.run(recreate=True)
        self.assertEqual(result["recreated"], ["beta"])
        self.assertEqual(self.container("beta").kwargs["environment"], {"MODE": "two"})
        self.assertEqual(result["drifted"], [])

    def test_remove_keeps_volumes_and_images(self) -> None:
        self.manager.run()
        result = self.manager.remove()

        self.assertEqual(result["stopped"], ["beta", "alpha"])
        self.assertEqual(result["removed"]["container"], ["beta", "alpha"])
        self.assertEqual(result["removed"]["network"], ["net"])
        self.assertIn("data", self.client.volumes.items)
        self.assertTrue(self.client.images.items)

    def test_unhealthy_container_degrades_stack(self) -> None:
        self.manager.run()
        self.container("alpha").set_state("running", health="unhealthy")
        health = self.manager.status()["health"]
        self.assertEqual(health["overall"], "degraded")
        self.assertIn("alpha: health=unhealthy", health["problems"])


class GenericCodeTests(unittest.TestCase):
    def test_docker_layer_knows_no_application_names(self) -> None:
        docker_dir = SRC / "agents_data_backend" / "docker"
        forbidden = ("mongo", "redis", "app-comm", "app-data", "app-sync")
        for path in docker_dir.rglob("*.py"):
            text = path.read_text().lower()
            for name in forbidden:
                self.assertNotIn(name, text, f"{path.relative_to(SRC)} mentions {name}")


if __name__ == "__main__":
    unittest.main()
