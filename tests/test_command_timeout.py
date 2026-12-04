"""A command's timeout_seconds reaches the runtime socket call; help keeps the default."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agents_system_cli.app.services.module_dispatcher import ModuleDispatcher
from lib.unix_socket.socket_client import SocketClient
from manifests import ManifestValidator

BACKEND_MANIFEST = ROOT / "src/agents_data_backend/resources/agents_data_backend.module.json"


class CommandTimeoutTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest = json.loads(BACKEND_MANIFEST.read_text())

    def test_manifest_accepts_positive_timeout_and_rejects_others(self) -> None:
        ManifestValidator().validate(self.manifest)
        for value in (0, -1, "60", 1.5, True):
            with self.subTest(value=value):
                broken = json.loads(BACKEND_MANIFEST.read_text())
                broken["commands"][0]["timeout_seconds"] = value
                with self.assertRaises(ValueError):
                    ManifestValidator().validate(broken)

    def _dispatcher(self):
        socket = MagicMock()
        socket.is_connected = True
        socket.is_healthy.return_value = True
        socket.send.return_value = MagicMock(successful=True, result={"ok": True})
        dispatcher = ModuleDispatcher.__new__(ModuleDispatcher)
        dispatcher.socket = socket
        return dispatcher, socket

    def test_execute_uses_command_timeout_and_help_the_default(self) -> None:
        dispatcher, socket = self._dispatcher()
        section = MagicMock(module_name="agents_data_backend")
        up = MagicMock(method=None, timeout_seconds=1800)
        up.name = "docker_up"
        dispatcher.dispatch(section, up, [])
        self.assertEqual(socket.send.call_args.kwargs["timeout"], 1800)
        dispatcher.dispatch_help(section, "docker_up", [])
        self.assertNotIn("timeout", socket.send.call_args.kwargs)

    def test_socket_client_forwards_timeout_to_the_request(self) -> None:
        client = MagicMock()
        SocketClient(client, MagicMock(), MagicMock()).send("m", "x", {}, timeout=1800)
        self.assertEqual(client.request.call_args.kwargs["timeout"], 1800)
        SocketClient(client, MagicMock(), MagicMock()).send("m", "x", {})
        self.assertIsNone(client.request.call_args.kwargs["timeout"])

    def test_backend_docker_up_waits_as_long_as_the_docker_runtime_client(self) -> None:
        from agents_data_backend.app.services.docker_runtime_client import DockerRuntimeClient
        up = next(c for c in self.manifest["commands"] if c["name"] == "docker_up")
        self.assertGreaterEqual(up["timeout_seconds"], DockerRuntimeClient.REQUEST_TIMEOUT)


if __name__ == "__main__":
    unittest.main()
