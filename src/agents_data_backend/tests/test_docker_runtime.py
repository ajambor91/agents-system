"""Docker root runtime: serves runtime/app Application; agents_data_backend reaches it over its Socket."""
from __future__ import annotations

import grp
import os
from pathlib import Path
import stat
import sys
import threading
import time
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from lib.runtime import ApplicationDispatcher, Request, RuntimeDispatchError
from agents_data_backend.app.services.app_service import AppService
from agents_data_backend.app.services.docker_service import DockerRuntimeError, DockerService
from agents_data_backend.app.socket import Socket
from agents_data_backend.runtime.app import Application
from agents_data_backend.runtime.runtime import runtime as runtime_module
from agents_data_backend.tests.test_docker_stack import StackTestCase


def configuration_for(socket_path: Path) -> object:
    class Configuration:
        MODULES_DIR = str(SRC)
        SYSTEM_DOCKER_RUNTIME_SOCKET = str(socket_path)
        SYSTEM_AGENT_RUNTIME_SOCKET = str(socket_path.with_name("main.sock"))
        USER_GROUP = grp.getgrgid(os.getgid()).gr_name
        MAX_MESSAGE_BYTES_BASE = "1024"
        MAX_MESSAGE_BYTES_MULTIPLIER = "1024"
    return Configuration()


class FakeHandshake:
    """Stands in for the shared runtime: records connect_docker_runtime."""

    def __init__(self, config) -> None:
        self.calls: list[str] = []

    def connect(self) -> bool:
        self.calls.append("connect")
        return True

    def send(self) -> None:
        self.calls.append("send")


def start_docker_runtime(test: unittest.TestCase, configuration) -> runtime_module.Runtime:
    """Run the Docker root runtime in a thread until the test ends."""
    with patch.object(runtime_module, "Socket", FakeHandshake):
        runtime = runtime_module.Runtime(configuration, Application(configuration))
    thread = threading.Thread(target=runtime.run, daemon=True)
    thread.start()
    socket_path = Path(configuration.SYSTEM_DOCKER_RUNTIME_SOCKET)
    deadline = time.monotonic() + 5
    while not socket_path.exists():
        test.assertLess(time.monotonic(), deadline, "Docker runtime socket did not appear")
        time.sleep(0.02)

    def stop() -> None:
        runtime.stop()
        thread.join(5)
    test.addCleanup(stop)
    return runtime


class DockerRuntimeTests(StackTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.socket_path = Path(self.tmp.name) / "run" / "docker.sock"
        self.configuration = configuration_for(self.socket_path)

    def test_announces_itself_after_binding_and_shares_socket_with_group(self) -> None:
        runtime = start_docker_runtime(self, self.configuration)
        deadline = time.monotonic() + 5
        while runtime._socket_client.calls != ["connect", "send"]:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)
        info = self.socket_path.stat()
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o660)
        self.assertEqual(info.st_gid, os.getgid())

    def test_service_runs_operations_through_the_runtime(self) -> None:
        start_docker_runtime(self, self.configuration)
        service = DockerService(Socket(self.configuration))
        self.assertEqual(service.run(health_timeout=5)["health"]["overall"], "healthy")
        self.assertEqual(service.status()["health"]["overall"], "healthy")

    def test_runtime_error_is_raised_with_details(self) -> None:
        start_docker_runtime(self, self.configuration)
        service = DockerService(Socket(self.configuration))
        with patch.object(Application, "stop", side_effect=RuntimeError("daemon down")):
            with self.assertRaises(DockerRuntimeError) as raised:
                service.stop()
        self.assertEqual(raised.exception.details["code"], "ACTION_FAILED")
        self.assertEqual(raised.exception.details["details"]["message"], "daemon down")

    def test_missing_runtime_fails_without_touching_docker(self) -> None:
        service = DockerService(Socket(self.configuration))
        with self.assertRaisesRegex(Exception, "Docker runtime is not running"):
            service.status()
        self.assertEqual(self.client.containers.items, {})

    def test_connect_docker_runtime_needs_the_socket(self) -> None:
        app_service = AppService(self.configuration)
        self.assertEqual(app_service.connect_docker_runtime()["Status"], "disconnected")
        start_docker_runtime(self, self.configuration)
        self.assertEqual(app_service.connect_docker_runtime(), {"Status": "connected"})

    def test_runtime_exposes_no_private_members(self) -> None:
        dispatcher = ApplicationDispatcher(Application(self.configuration))
        self.addCleanup(dispatcher.shutdown)
        for method in ("_docker_service", "_configuration", "__init__"):
            request = Request({"operation": "call", "request_id": "r",
                               "payload": {"method": method, "kwargs": {}}})
            with self.assertRaises(RuntimeDispatchError) as raised:
                dispatcher.dispatch(request)
            self.assertEqual(raised.exception.code, "METHOD_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
