"""The shipped docker-compose.yml: nothing on the network, no passwords, every secret only where it is needed."""
from __future__ import annotations

from pathlib import Path
import re
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from docker.utils.build import exclude_paths
import yaml

from agents_data_office.app.services.service_secrets import ServiceSecrets

COMPOSE = SRC / "agents_data_backend/docker/docker_files/docker-compose.yml"


class ComposeFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]

    def test_ports_are_published_on_loopback_only(self) -> None:
        for name, service in self.services.items():
            for port in service.get("ports", []):
                self.assertTrue(str(port).startswith("127.0.0.1:"), f"{name}: {port}")

    def test_the_rank_in_a_name_says_what_the_service_may(self) -> None:
        """docs/pl/ranks.md: only an officium decides about rights, and a ministerium holds nothing that others depend on."""
        ranks = {name: name.rpartition("_")[2] for name, service in self.services.items() if "build" in service}
        self.assertEqual(set(ranks.values()), {"officium", "cancellaria", "ministerium"})

        def mounting(part: str) -> set[str]:
            return {ranks.get(name, name) for name, service in self.services.items() for volume in service.get("volumes", []) if re.search(part, volume)}

        # The key that signs the rights, and the register where they are written down.
        self.assertEqual(mounting(r"/private\b"), {"officium"})
        self.assertEqual(mounting(r":/office/registry$"), {"officium"})
        for name, service in self.services.items():
            for needed in service.get("depends_on", {}):
                self.assertNotEqual(ranks.get(needed), "ministerium", f"{name} -> {needed}")

    def test_the_databases_are_not_published(self) -> None:
        self.assertEqual({name for name, service in self.services.items() if service.get("ports")}, {"authorization_officium", "mail_ministerium", "forum_ministerium", "sync_ministerium", "silva_rerum_cancellaria", "metrica_regni_cancellaria"})
        # The side door of the lists takes notes of everybody.
        self.assertEqual(self.services["metrica_regni_cancellaria"]["ports"], ["127.0.0.1:3005:3005"])

    def test_passwords_are_files_of_the_office_and_never_text(self) -> None:
        text = COMPOSE.read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?i)password[=:]|requirepass|://[^/\s]*@")
        for name, service in self.services.items():
            with self.subTest(service=name):
                secrets = [volume for volume in service.get("volumes", []) if "/secrets" in volume]
                # A whole secrets directory would hand one service the passwords of all.
                self.assertTrue(all(volume.startswith(f"${{DATA_OFFICE_DIR}}/secrets/") and volume.endswith(":ro") for volume in secrets), secrets)
                self.assertLessEqual(len(secrets), 1)
        self.assertEqual({name for name, service in self.services.items() if any("/private" in volume for volume in service.get("volumes", []))}, {"authorization_officium"})
        self.assertEqual({name for name, service in self.services.items() if any(volume.endswith(":/office/registry") for volume in service.get("volumes", []))}, {"authorization_officium"})

    def test_every_mounted_secret_is_one_the_office_makes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ServiceSecrets(Path(directory)).create_missing()
            for name, service in self.services.items():
                for volume in service.get("volumes", []):
                    if "/secrets/" in volume:
                        source = Path(directory, volume.split(":")[0].removeprefix("${DATA_OFFICE_DIR}/"))
                        self.assertTrue(any(source.iterdir()), f"{name}: {volume}")

    def test_only_the_node_packages_enter_the_images(self) -> None:
        """The context is the whole src, where Python and its settings lie too: they may neither enter an image nor make it out of date."""
        patterns = [line for line in (SRC / ".dockerignore").read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
        entering = {path for path in exclude_paths(str(SRC), patterns) if (SRC / path).is_file()}
        apps = {path.parent.name for path in SRC.glob("*/package.json")}
        self.assertEqual({Path(path).parts[0] for path in entering}, apps | {"shared", "package.json", "package-lock.json", "tsconfig.base.json", ".dockerignore"})
        self.assertEqual([path for path in entering if path.startswith("shared/") and not path.startswith("shared/lib/")], [], "shared is a Python package too")
        self.assertEqual([path for path in entering if {"tests", "dist", "node_modules"} & set(Path(path).parts) or path.endswith(".md")], [])
        built = {name: service["build"] for name, service in self.services.items() if "build" in service}
        self.assertEqual(set(built), apps)
        manifests = {path for path in entering if path.endswith("package.json")}
        for name, build in built.items():
            self.assertEqual((COMPOSE.parent / build["context"]).resolve(), SRC)
            self.assertEqual(build["dockerfile"], f"{name}/Dockerfile")
            self.assertIn(build["dockerfile"], entering)
            # npm looks for a package it was not given among those that strangers publish.
            copied = re.findall(r"^COPY ((?:\S+ )+)\S+$", (SRC / build["dockerfile"]).read_text(encoding="utf-8"), re.MULTILINE)
            self.assertEqual(manifests - set(" ".join(copied).split()), set(), name)

    def test_awaited_services_have_a_healthcheck(self) -> None:
        for name, service in self.services.items():
            for dependency, options in service.get("depends_on", {}).items():
                self.assertEqual(options["condition"], "service_healthy", f"{name} -> {dependency}")
                self.assertIn("healthcheck", self.services[dependency], f"{name} -> {dependency}")


if __name__ == "__main__":
    unittest.main()
