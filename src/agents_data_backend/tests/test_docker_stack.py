"""Generic Docker stack management: compose file -> Docker, ownership by labels."""
from __future__ import annotations

from pathlib import Path
import shutil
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
from agents_data_office.app.services.service_secrets import ServiceSecrets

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


class FakeConfiguration:
    DATA_OFFICE_DIR = "/srv/office"

    @staticmethod
    def schema() -> dict[str, type]:
        return {"DATA_OFFICE_DIR": str}


def reset_singletons() -> None:
    ComposeState._instance = None
    CandidatesState._instance = None
    for attribute in ("_candidates", "_compose", "_docker_states", "_docker_units"):
        setattr(ClassBuilder, attribute, None)
    Transport._configuration = None


class StackTestCase(unittest.TestCase):
    compose_text = COMPOSE
    # Where the compose file lies, seen from the context of its images.
    compose_directory = "."

    def setUp(self) -> None:
        reset_singletons()
        self.addCleanup(reset_singletons)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.compose_path = Path(self.tmp.name, self.compose_directory, "docker-compose.yml")
        self.compose_path.parent.mkdir(parents=True, exist_ok=True)
        self.compose_path.write_text(self.compose_text)
        # The compose file is no part of the images.
        Path(self.tmp.name, ".dockerignore").write_text("docker-compose.yml\n")
        self.client = FakeDockerClient()
        for patcher in (
            patch("docker.from_env", return_value=self.client),
            patch.object(StackManager, "docker_compose_file", new_callable=PropertyMock,
                         return_value=str(self.compose_path)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        Transport.set_configuration(FakeConfiguration())
        self.manager = DockerManager()

    def container(self, name: str):
        return self.client.containers.items[name]


class ShippedStackTests(StackTestCase):
    """docker-compose.yml of this repository through the real deploying code."""

    compose_directory = "agents_data_backend/docker/docker_files"
    compose_text = (SRC / compose_directory / "docker-compose.yml").read_text(encoding="utf-8")

    def setUp(self) -> None:
        self.office = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.office)
        with patch.object(FakeConfiguration, "DATA_OFFICE_DIR", str(self.office)):
            super().setUp()

    def test_nothing_starts_before_the_office_is_founded(self) -> None:
        with self.assertRaisesRegex(Exception, f"Missing on this host: {self.office}/"):
            self.manager.run()
        self.assertEqual(list(self.office.iterdir()), [])

    def test_every_container_gets_only_its_own_part_of_the_office(self) -> None:
        for name in ("public", "registry", "private"):
            (self.office / name).mkdir()
        ServiceSecrets(self.office).create_missing()
        self.manager.run()
        seen = {name: {(mount["Target"], str(Path(mount["Source"]).relative_to(self.office)), mount["ReadOnly"])
                       for mount in container.kwargs["mounts"] if mount["Type"] == "bind" and mount["Source"].startswith(str(self.office))}
                for name, container in self.client.containers.items.items()}
        self.assertEqual(seen, {
            "authorization_officium": {("/office/public", "public", True), ("/office/registry", "registry", False), ("/office/private", "private", True),
                           ("/run/office", "secrets/authorization_officium", True)},
            "mail_ministerium": {("/office/public", "public", True), ("/office/registry", "registry", True), ("/run/office", "secrets/mail_ministerium", True)},
            "forum_ministerium": {("/office/public", "public", True), ("/office/registry", "registry", True), ("/run/office", "secrets/redis-streams/client", True)},
            "sync_ministerium": set(),
            "silva_rerum_cancellaria": {("/office/public", "public", True), ("/office/registry", "registry", True), ("/run/office", "secrets/silva_rerum_cancellaria", True)},
            "metrica_regni_cancellaria": {("/office/public", "public", True), ("/office/registry", "registry", True), ("/run/office", "secrets/metrica_regni_cancellaria", True)},
            "redis-index": {("/run/office", "secrets/redis-index/server", True)},
            "redis-streams": {("/run/office", "secrets/redis-streams/server", True)},
            "redis-cache": {("/run/office", "secrets/redis-cache/server", True)},
            "mongodb": {("/run/office", "secrets/mongodb", True)},
        })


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

    def test_new_code_of_a_service_rebuilds_its_image_and_container(self) -> None:
        source = self.compose_path.parent / "beta" / "index.js"
        source.parent.mkdir()
        source.write_text("old")
        (self.compose_path.parent / ".dockerignore").write_text("# not in the image\ndocker-compose.yml\n**/dist\n")
        self.manager.run()
        (source.parent / "dist").mkdir()
        (source.parent / "dist" / "index.js").write_text("built")
        self.assertEqual(self.manager.run(recreate=True)["recreated"], [])

        source.write_text("new")
        self.assertEqual({(unit["kind"], unit["key"]) for unit in self.manager.run()["drifted"]}, {("image", "beta"), ("container", "beta")})
        self.assertEqual(len(self.client.images.builds), 1)
        self.assertEqual(len(self.manager.run(recreate=True)["recreated"]), 2)
        self.assertEqual(len(self.client.images.builds), 2)
        self.assertEqual(self.manager.run(recreate=True)["recreated"], [])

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

    def test_a_bind_source_elsewhere_on_the_host_has_to_exist(self) -> None:
        office = Path(self.tmp.name) / "office"
        text = COMPOSE.replace("- data:/data", f"- data:/data\n      - ./here:/here\n      - {office}:/office:ro")
        self.compose_path.write_text(text)
        self.manager.refresh()
        with self.assertRaisesRegex(Exception, f"Missing on this host: {office}"):
            self.manager.run()
        self.assertFalse(office.exists())
        office.write_text("a file is fine too")
        self.manager.run()
        self.assertTrue((self.compose_path.parent / "here").is_dir())
        self.assertEqual(self.container("alpha").status, "running")

    def test_containers_of_services_that_are_gone_make_room_for_the_new_ones(self) -> None:
        self.manager.run()
        foreign = self.client.containers.add_foreign("gamma")
        self.compose_path.write_text(COMPOSE.replace("  beta:", "  beta_ministerium:"))

        # Left alone until asked, and told of.
        result = self.manager.run()
        self.assertEqual((result["retired"], result["removed"]), (["beta"], []))
        self.assertEqual(self.manager.status()["retired"], ["beta"])
        self.assertEqual(self.container("beta").status, "running")

        self.client.containers.events.clear()
        result = self.manager.run(recreate=True)
        self.assertEqual((result["retired"], result["removed"]), ([], ["beta"]))
        self.assertEqual(self.client.containers.events[:2], [("stop", "beta"), ("remove", "beta")])
        self.assertEqual(set(self.client.containers.items), {"alpha", "beta_ministerium", "gamma"})
        self.assertEqual((foreign.status, set(self.client.volumes.items)), ("running", {"data"}))

        self.compose_path.write_text(COMPOSE)
        self.assertIn("beta_ministerium", self.manager.stop()["stopped"])
        self.assertIn("beta_ministerium", self.manager.remove()["removed"]["container"])
        self.assertEqual(set(self.client.containers.items), {"gamma"})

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
        forbidden = ("mongo", "redis", "forum_ministerium", "mail_ministerium", "sync_ministerium", "silva_rerum_cancellaria", "metrica_regni_cancellaria")
        for path in docker_dir.rglob("*.py"):
            text = path.read_text().lower()
            for name in forbidden:
                self.assertNotIn(name, text, f"{path.relative_to(SRC)} mentions {name}")


if __name__ == "__main__":
    unittest.main()
