"""Main runtime and manager runtime over real sockets: the second one learns who asked the first."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

from agents_manager.app.socket.socket import Socket
from lib.ipc_gate import CallAttestor, IpcGate
from lib.ipc_gate.tests.office_case import ME, OfficeCase
from lib.runtime import Runtime, RuntimeSettings, current_caller
from lib.unix_socket import SocketClientBuilder, SocketConfiguration

MANAGER = "agents_manager_runtime"
FIRST, SECOND = "ipc/main/agents_manager/login_status/mimir", f"ipc/{MANAGER}/login_status/mimir"


class ManagerApplication:
    def __init__(self) -> None:
        self.callers: list[Any] = []

    def login_status(self, agent_name: str) -> str:
        self.callers.append(current_caller())
        return agent_name


class MainApplication:
    def __init__(self, manager: Socket) -> None:
        self._manager = manager

    def execute(self, module_name: str, method_name: str, flags: dict[str, Any]) -> dict[str, Any]:
        response = self._manager.send(method_name, {"agent_name": flags["name"]})
        return {"successful": response.successful, "result": response.result, "error": response.error}


class TwoRuntimesTests(OfficeCase):
    def setUp(self) -> None:
        super().setUp()
        sockets = Path(self.directory).parent
        self.manager_application = ManagerApplication()
        self.serve(self.manager_application, sockets / "manager.sock",
                   IpcGate(MANAGER, self.files, attesting_accounts={"main": ME}, clock=lambda: self.now))

        class Settings:
            SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET = sockets / "manager.sock"
            MAX_MESSAGE_BYTES_BASE = 1024
            MAX_MESSAGE_BYTES_MULTIPLIER = 64

        attestor = CallAttestor("main", self.files, lambda: self.now)
        self.serve(MainApplication(Socket(Settings())), sockets / "main.sock",
                   IpcGate("main", self.files, attestor=attestor, clock=lambda: self.now))
        self.main_socket = sockets / "main.sock"

    def serve(self, application: object, path: Path, gate: IpcGate) -> None:
        started = threading.Event()
        runtime = Runtime.for_application(application, RuntimeSettings(path), on_started=started.set, gate=gate)
        thread = threading.Thread(target=runtime.run, daemon=True)
        thread.start()
        self.assertTrue(started.wait(5))
        self.addCleanup(thread.join, 5)
        self.addCleanup(runtime.stop)

    def ask(self) -> Any:
        client = SocketClientBuilder().create(SocketConfiguration(
            socket_path=self.main_socket, maximum_response_bytes=65536, connect_timeout=5, request_timeout=5)).get()
        client.connect()
        try:
            return client.send("agents_system", "execute", kwargs={
                "module_name": "agents_manager", "method_name": "login_status", "flags": {"name": "mimir"}})
        finally:
            client.close()

    def test_each_runtime_judges_the_same_caller(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root has every right")
        refused = self.ask()
        self.assertEqual((False, "NO_RIGHT"), (refused.successful, refused.error["code"]))
        self.office.grant(ME, FIRST, 1)
        second = self.ask()
        self.assertTrue(second.successful)
        self.assertEqual((False, "NO_RIGHT"), (second.result["successful"], second.result["error"]["code"]))
        self.assertEqual([], self.manager_application.callers)
        self.office.grant(ME, SECOND, 1)
        self.assertEqual("mimir", self.ask().result["result"])
        [caller] = self.manager_application.callers
        self.assertEqual((ME, os.geteuid(), "main"), (caller.account, caller.uid, caller.via))
        self.assertIsNone(current_caller())
        self.office.ban(ME, SECOND, "remont")
        self.assertIn("BANNED: remont", self.ask().result["error"]["message"])
