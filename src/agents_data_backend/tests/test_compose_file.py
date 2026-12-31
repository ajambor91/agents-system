"""The shipped docker-compose.yml: nothing on the network, no passwords, every secret only where it is needed."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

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

    def test_the_databases_are_not_published(self) -> None:
        self.assertEqual({name for name, service in self.services.items() if service.get("ports")}, {"app-office", "app-data", "app-comm", "app-sync"})

    def test_passwords_are_files_of_the_office_and_never_text(self) -> None:
        text = COMPOSE.read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?i)password[=:]|requirepass|://[^/\s]*@")
        for name, service in self.services.items():
            with self.subTest(service=name):
                secrets = [volume for volume in service.get("volumes", []) if "/secrets" in volume]
                # A whole secrets directory would hand one service the passwords of all.
                self.assertTrue(all(volume.startswith(f"${{DATA_OFFICE_DIR}}/secrets/") and volume.endswith(":ro") for volume in secrets), secrets)
                self.assertLessEqual(len(secrets), 1)
        self.assertEqual({name for name, service in self.services.items() if any("/private" in volume for volume in service.get("volumes", []))}, {"app-office"})
        self.assertEqual({name for name, service in self.services.items() if any(volume.endswith(":/office/registry") for volume in service.get("volumes", []))}, {"app-office"})

    def test_every_mounted_secret_is_one_the_office_makes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ServiceSecrets(Path(directory)).create_missing()
            for name, service in self.services.items():
                for volume in service.get("volumes", []):
                    if "/secrets/" in volume:
                        source = Path(directory, volume.split(":")[0].removeprefix("${DATA_OFFICE_DIR}/"))
                        self.assertTrue(any(source.iterdir()), f"{name}: {volume}")

    def test_awaited_services_have_a_healthcheck(self) -> None:
        for name, service in self.services.items():
            for dependency, options in service.get("depends_on", {}).items():
                self.assertEqual(options["condition"], "service_healthy", f"{name} -> {dependency}")
                self.assertIn("healthcheck", self.services[dependency], f"{name} -> {dependency}")


if __name__ == "__main__":
    unittest.main()
