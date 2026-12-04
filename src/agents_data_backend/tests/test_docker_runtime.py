"""Root Docker runtime: socket API, transport selection and no retry after sending."""
from __future__ import annotations

import grp
import os
from pathlib import Path
import stat
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from lib.runtime import ApplicationDispatcher, Request, RuntimeDispatchError
from agents_data_backend.app.services.docker_runtime_client import DockerRuntimeError
from agents_data_backend.app.services.docker_service import DockerService
from agents_data_backend.runtime.app import Application
from agents_data_backend.runtime.runtime import Runtime
from agents_data_backend.tests.test_docker_stack import StackTestCase


def configuration_for(socket_path: Path) -> object:
    class Configuration:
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

    def start_runtime(self):
        runtime = Runtime(self.configuration, Application(self.configuration))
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
        return runtime

    def test_socket_is_shared_with_the_configured_group(self) -> None:
        self.start_runtime()
        info = self.socket_path.stat()
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o660)
        self.assertEqual(info.st_gid, os.getgid())

    def test_service_runs_operations_through_the_runtime(self) -> None:
        self.start_runtime()
        service = DockerService(self.configuration)
        with patch.object(DockerService, "_local", side_effect=AssertionError("local fallback used")):
            result = service.run(health_timeout=5)
            self.assertEqual(result["health"]["overall"], "healthy")
            self.assertEqual(service.status()["health"]["overall"], "healthy")

    def test_runtime_error_is_raised_without_local_retry(self) -> None:
        self.start_runtime()
        service = DockerService(self.configuration)
        with patch.object(Application, "stop", side_effect=RuntimeError("daemon down")), \
                patch.object(DockerService, "_local", side_effect=AssertionError("local fallback used")):
            with self.assertRaises(DockerRuntimeError) as raised:
                service.stop()
        self.assertEqual(raised.exception.details["code"], "ACTION_FAILED")
        self.assertEqual(raised.exception.details["details"]["message"], "daemon down")

    def test_missing_socket_falls_back_to_local_manager(self) -> None:
        service = DockerService(self.configuration)
        self.assertFalse(self.socket_path.exists())
        self.assertEqual(service.run(health_timeout=5)["health"]["overall"], "healthy")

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
