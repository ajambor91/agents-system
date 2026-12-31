"""The shipped docker-compose.yml: nothing on the network, real health of the data stores."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

import yaml

COMPOSE = SRC / "agents_data_backend/docker/docker_files/docker-compose.yml"


class ComposeFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]

    def test_ports_are_published_on_loopback_only(self) -> None:
        for name, service in self.services.items():
            for port in service.get("ports", []):
                self.assertTrue(str(port).startswith("127.0.0.1:"), f"{name}: {port}")

    def test_awaited_services_have_a_healthcheck(self) -> None:
        for name, service in self.services.items():
            for dependency, options in service.get("depends_on", {}).items():
                self.assertEqual(options["condition"], "service_healthy", f"{name} -> {dependency}")
                self.assertIn("healthcheck", self.services[dependency], f"{name} -> {dependency}")


if __name__ == "__main__":
    unittest.main()
