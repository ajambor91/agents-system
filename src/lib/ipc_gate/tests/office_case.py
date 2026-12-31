"""An IPC office in a temporary directory, owned by whoever runs the tests."""
from __future__ import annotations

import logging
import os
import pwd
import tempfile
import unittest
from pathlib import Path
from typing import Any

from agents_ipc_office.app.services.office_service import OfficeService
from lib.ipc_gate import CallAttestor, IpcGate
from lib.office import OfficeFiles
from lib.runtime import PeerCredentials, Request

NOW = 1_800_000_000
ACCOUNTS = {0: "root", 980: "user-system", 1000: "operator", 1007: "mimir", 1008: "hugin"}
UIDS = {name: uid for uid, name in ACCOUNTS.items()}
ME = pwd.getpwuid(os.geteuid()).pw_name


class OfficeCase(unittest.TestCase):
    def setUp(self) -> None:
        logging.disable(logging.CRITICAL)  # refusals are expected here
        self.addCleanup(logging.disable, logging.NOTSET)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.now = NOW
        self.directory = Path(temporary.name) / "office"
        self.office = OfficeService(self.directory, clock=lambda: self.now, effective_uid=lambda: 0, office_account=ME)
        self.office.init(ME)
        self.files = OfficeFiles(self.directory)

    def gate(self, runtime_name: str) -> IpcGate:
        is_main = runtime_name == "main"
        return IpcGate(runtime_name, self.files, attesting_accounts={} if is_main else {"main": "user-system"},
                       attestor=CallAttestor("main", self.files, lambda: self.now) if is_main else None,
                       clock=lambda: self.now, account_of=ACCOUNTS.__getitem__)

    @staticmethod
    def request(account: str, payload: dict[str, Any], metadata: Any = None) -> Request:
        body = {"operation": "x", "request_id": "r-1", "payload": payload}
        request = Request({**body, "metadata": metadata} if metadata is not None else body)
        request.bind_peer(PeerCredentials(pid=1, uid=UIDS[account], gid=1))
        return request
