"""The agents_manager client opens one connection per request to the manager runtime."""
from __future__ import annotations

import grp
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from lib.runtime import Runtime, RuntimeSettings
from lib.runtime.runtime_request_handler import RuntimeRequestHandler
from agents_manager.app.services.app_service import AppService
from agents_manager.app.socket.socket import AgentsRuntimeUnavailable, Socket


class ManagerRuntime:
    def __init__(self) -> None:
        self.calls = 0

    def run_agent(self, agent_name: str, message: str):
        self.calls += 1
        return {"agent": agent_name, "message": message}


def configuration(socket_path: Path):
    settings = type("Configuration", (), {
        "SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET": str(socket_path),
        "MAX_MESSAGE_BYTES_BASE": "1024",
        "MAX_MESSAGE_BYTES_MULTIPLIER": "1024",
    })
    return settings()


class SocketPerRequestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.socket_path = Path(self.tmp.name) / "manager.sock"
        idle = patch.object(RuntimeRequestHandler, "IDLE_TIMEOUT_SECONDS", 0.2)
        idle.start()
        self.addCleanup(idle.stop)
        self.app = ManagerRuntime()
        self.start_runtime()
        self.socket = Socket(configuration(self.socket_path))

    def start_runtime(self) -> None:
        started = threading.Event()
        group = grp.getgrgid(os.getgid()).gr_name
        self.runtime = Runtime.for_application(self.app, RuntimeSettings(self.socket_path, socket_group=group),
                                               on_started=started.set)
        self.thread = threading.Thread(target=self.runtime.run, daemon=True)
        self.thread.start()
        self.assertTrue(started.wait(5), "runtime did not start")

    def stop_runtime(self) -> None:
        self.runtime.stop()
        self.thread.join(5)

    def tearDown(self) -> None:
        self.stop_runtime()

    def run_agent(self, message: str):
        return self.socket.send("run_agent", {"agent_name": "mimir", "message": message})

    def test_requests_survive_the_server_idle_timeout(self) -> None:
        self.assertEqual(self.run_agent("first").result["message"], "first")
        time.sleep(0.5)  # longer than the idle timeout: a kept connection would be closed by now
        self.assertEqual(self.run_agent("second").result["message"], "second")
        self.assertEqual(self.app.calls, 2)

    def test_a_runtime_restart_between_requests_is_harmless(self) -> None:
        self.run_agent("before")
        self.stop_runtime()
        self.start_runtime()
        self.assertEqual(self.run_agent("after").result["message"], "after")

    def test_missing_socket_is_a_clear_error_without_a_request(self) -> None:
        self.stop_runtime()
        with self.assertRaises(AgentsRuntimeUnavailable) as raised:
            self.run_agent("nobody")
        self.assertIn("brak socketu", str(raised.exception))
        self.start_runtime()  # for tearDown

    def test_a_failed_request_is_not_sent_again(self) -> None:
        with patch("lib.unix_socket.socket_client.SocketClient.send", side_effect=OSError("broken pipe")) as send:
            with self.assertRaises(OSError):
                self.run_agent("once")
        self.assertEqual(send.call_count, 1)

    def test_handshake_only_checks_the_socket(self) -> None:
        self.assertTrue(self.socket.connect())
        self.assertTrue(self.socket.available)


class ExecResultTests(unittest.TestCase):
    def test_a_failing_action_returns_json_serializable_details(self) -> None:
        with patch("agents_manager.app.services.app_service.Socket") as socket_class:
            socket_class.return_value.send.side_effect = AgentsRuntimeUnavailable("brak socketu /run/x.sock")
            result = AppService(object()).exec("run", {"name": "mimir", "message": "hi"})
        self.assertEqual(json.loads(json.dumps(result))["details"], "brak socketu /run/x.sock")


if __name__ == "__main__":
    unittest.main()
