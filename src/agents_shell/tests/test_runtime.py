"""Shell root runtime: socket, caller identity from SO_PEERCRED, concurrency, asystem routing."""
from __future__ import annotations

import grp
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from lib.runtime import RUNTIME_SOCKET_VARIABLES
from lib.unix_socket import SocketClientBuilder, SocketConfiguration
from agents_shell.app.application import ShellApplication
from agents_shell.runtime.runtime import RUNTIME_NAME, Runtime
from agents_system_cli.app.services.module_dispatcher import ModuleDispatcher
from agents_system_cli.app.services.renderer import Renderer

MANIFEST = json.loads((SRC / "agents_shell/resources/agents_shell.module.json").read_text())


def configuration_for(socket_path: Path) -> object:
    class Configuration:
        MODULES_DIR = str(SRC)
        SYSTEM_SHELL_RUNTIME_SOCKET = str(socket_path)
        USER_GROUP = grp.getgrgid(os.getgid()).gr_name
        MAX_MESSAGE_BYTES_BASE = "1024"
        MAX_MESSAGE_BYTES_MULTIPLIER = "1024"
    return Configuration()


class ShellRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.socket_path = Path(self.tmp.name) / "run" / "shell.sock"
        self.configuration = configuration_for(self.socket_path)
        runtime = Runtime(self.configuration, ShellApplication(self.configuration, MANIFEST))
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

    def test_runtime_name_maps_to_the_socket_variable(self) -> None:
        self.assertEqual(RUNTIME_SOCKET_VARIABLES[RUNTIME_NAME], "SYSTEM_SHELL_RUNTIME_SOCKET")

    def test_socket_is_open_to_every_local_account(self) -> None:
        deadline = time.monotonic() + 5  # the socket appears a moment before its mode is set
        while stat.S_IMODE(self.socket_path.stat().st_mode) != 0o666 and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(stat.S_IMODE(self.socket_path.stat().st_mode), 0o666)

    def test_command_runs_as_the_connected_process_user(self) -> None:
        response = self.send("execute", module_name="agents_shell", method_name="shell_exec",
                             flags={"command": "id -u; echo $USER"})
        self.assertTrue(response.successful, response.error)
        self.assertEqual(response.result["stdout"].split(), [str(os.getuid()), os.environ.get("USER") or response.result["user"]])

    def test_forged_runtime_context_is_ignored(self) -> None:
        response = self.send("execute", module_name="agents_shell", method_name="shell_exec",
                             flags={"command": "id -u"}, _runtime={"peer": {"pid": 1, "uid": 0, "gid": 0}})
        self.assertTrue(response.successful, response.error)
        self.assertEqual(response.result["stdout"].strip(), str(os.getuid()))

    def test_requests_run_concurrently(self) -> None:
        results: list = []
        slow = threading.Thread(target=lambda: results.append(self.send(
            "execute", module_name="agents_shell", method_name="shell_exec", flags={"command": "sleep 2; echo slow"})))
        started = time.monotonic()
        slow.start()
        time.sleep(0.2)
        fast = self.send("execute", module_name="agents_shell", method_name="shell_exec", flags={"command": "echo fast"})
        self.assertLess(time.monotonic() - started, 1.5, "fast command waited for the slow one")
        self.assertEqual(fast.result["stdout"], "fast\n")
        slow.join(10)
        self.assertEqual(results[0].result["stdout"], "slow\n")

    def test_busy_session_is_an_answer_at_once_and_a_failure_of_the_console(self) -> None:
        started = Path(self.tmp.name) / "started"
        slow = threading.Thread(target=self.send, args=("execute",), kwargs={
            "module_name": "agents_shell", "method_name": "shell_exec",
            "flags": {"command": f"touch {started}; sleep 2", "session": "one"}})
        slow.start()
        deadline = time.monotonic() + 5
        while not started.exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)
        asked = time.monotonic()
        response = self.send("execute", module_name="agents_shell", method_name="shell_exec",
                             flags={"command": "echo no", "session": "one"})
        self.assertLess(time.monotonic() - asked, 1)
        slow.join(10)
        self.assertTrue(response.successful, "a refusal is an answer of the module, not an error of the runtime")
        self.assertEqual(response.result["status"], "session_busy")
        for mode, stream in (("human", "stderr"), ("json", "stdout")):
            shown = Renderer(self.configuration, mode).command_result(response.result)
            self.assertEqual(shown.exit_code, 1)
            self.assertIn("one", getattr(shown, stream))

    def test_help_runs_in_the_runtime(self) -> None:
        response = self.send("help", module_name="agents_shell", method_name="shell_exec", flags={})
        self.assertTrue(response.successful)
        self.assertEqual(response.result["command"]["name"], "shell_exec")

    def test_asystem_routes_the_module_to_its_runtime(self) -> None:
        dispatcher = ModuleDispatcher.__new__(ModuleDispatcher)
        dispatcher.configuration = self.configuration
        section = MagicMock(module_name="agents_shell", runtime=[RUNTIME_NAME])
        command = MagicMock(method=None, timeout_seconds=60)
        command.name = "shell_exec"
        result = dispatcher._send_to_module_runtime(RUNTIME_NAME, "execute", {
            "module_name": "agents_shell", "method_name": "shell_exec", "flags": {"command": "echo routed"},
        }, 60)
        self.assertTrue(result.successful, result.error)
        self.assertEqual(result.result["stdout"], "routed\n")


if __name__ == "__main__":
    unittest.main()
