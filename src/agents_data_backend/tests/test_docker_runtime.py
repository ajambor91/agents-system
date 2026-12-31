"""Docker root runtime serves the whole agents_data_backend application; asystem reaches it directly."""
from __future__ import annotations

import grp
import json
import os
from pathlib import Path
import stat
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from lib.runtime import ApplicationDispatcher, Request, RuntimeDispatchError
from lib.unix_socket import SocketClientBuilder, SocketConfiguration
from agents_data_backend.app.application import DataBackendApplication
from agents_data_backend.runtime.runtime import RUNTIME_NAME, Runtime
from agents_data_backend.tests.test_docker_stack import StackTestCase
from agents_system_cli.app.services.module_dispatcher import ModuleDispatcher

MANIFEST = json.loads((SRC / "agents_data_backend/resources/agents_data_backend.module.json").read_text())


def configuration_for(socket_path: Path) -> object:
    class Configuration:
        MODULES_DIR = str(SRC)
        SYSTEM_DOCKER_RUNTIME_SOCKET = str(socket_path)
        USER_GROUP = grp.getgrgid(os.getgid()).gr_name
        MAX_MESSAGE_BYTES_BASE = "1024"
        MAX_MESSAGE_BYTES_MULTIPLIER = "1024"
    return Configuration()


class DockerRuntimeTests(StackTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.socket_path = Path(self.tmp.name) / "run" / "docker.sock"
        self.configuration = configuration_for(self.socket_path)

    def start_runtime(self) -> None:
        runtime = Runtime(self.configuration, DataBackendApplication(self.configuration, MANIFEST))
        thread = threading.Thread(target=runtime.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 5
        while not self.socket_path.exists():
            self.assertLess(time.monotonic(), deadline, "runtime socket did not appear")
            time.sleep(0.02)

        def stop() -> None:
            runtime.stop()
            thread.join(5)
        self.addCleanup(stop)

    def send(self, method: str, **kwargs):
        client = SocketClientBuilder().create(SocketConfiguration(self.socket_path, 5, 30, 1 << 20)).get()
        client.connect()
        try:
            return client.send(method=method, kwargs=kwargs)
        finally:
            client.close()

    def test_socket_is_shared_with_the_configured_group(self) -> None:
        self.start_runtime()
        deadline = time.monotonic() + 5  # the socket appears a moment before its mode is set
        while stat.S_IMODE(self.socket_path.stat().st_mode) != 0o660 and time.monotonic() < deadline:
            time.sleep(0.02)
        info = self.socket_path.stat()
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o660)
        self.assertEqual(info.st_gid, os.getgid())

    def test_execute_and_help_run_in_the_runtime(self) -> None:
        self.start_runtime()
        up = self.send("execute", module_name="agents_data_backend", method_name="docker_up",
                       flags={"run": True, "health_timeout": 5})
        self.assertTrue(up.successful)
        self.assertEqual(up.result["health"]["overall"], "healthy")
        self.assertIn("alpha", self.client.containers.items)
        help_response = self.send("help", module_name="agents_data_backend", method_name="docker_up", flags={})
        self.assertEqual(help_response.result["command"]["name"], "docker_up")

    def test_asystem_sends_module_commands_to_its_runtime(self) -> None:
        self.start_runtime()
        dispatcher = ModuleDispatcher.__new__(ModuleDispatcher)
        dispatcher.configuration = self.configuration
        dispatcher.socket = MagicMock()
        dispatcher.loader = MagicMock()
        section = SimpleNamespace(module_name="agents_data_backend", runtime=[RUNTIME_NAME])
        command = SimpleNamespace(name="docker_status", method=None, timeout_seconds=120)
        result = dispatcher.dispatch(section, command, [])
        self.assertIn("health", result)
        dispatcher.socket.send.assert_not_called()
        dispatcher.loader.load.assert_not_called()

    def test_asystem_runs_the_module_locally_without_its_runtime(self) -> None:
        dispatcher = ModuleDispatcher.__new__(ModuleDispatcher)
        dispatcher.configuration = self.configuration
        dispatcher.socket = MagicMock()
        dispatcher.loader = MagicMock()
        dispatcher.loader.load.return_value.execute.return_value = {"local": True}
        section = SimpleNamespace(module_name="agents_data_backend", runtime=[RUNTIME_NAME])
        command = SimpleNamespace(name="docker_status", method=None, timeout_seconds=120)
        self.assertEqual(dispatcher.dispatch(section, command, []), {"local": True})
        dispatcher.socket.send.assert_not_called()

    def test_runtime_exposes_no_private_members(self) -> None:
        dispatcher = ApplicationDispatcher(DataBackendApplication(self.configuration, MANIFEST))
        self.addCleanup(dispatcher.shutdown)
        for method in ("_app_service", "_help_service", "__init__"):
            request = Request({"operation": "call", "request_id": "r",
                               "payload": {"method": method, "kwargs": {}}})
            with self.assertRaises(RuntimeDispatchError) as raised:
                dispatcher.dispatch(request)
            self.assertEqual(raised.exception.code, "METHOD_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
