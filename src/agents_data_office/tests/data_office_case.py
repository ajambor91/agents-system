"""A data office in a temporary directory, owned by whoever runs the tests, with the real Node.js services."""
from __future__ import annotations

import os
import pwd
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from agents_data_office.app.services import AnnouncementsService, AppService, HumanClient, KeysService, RightsService, RoomsService
from lib.office import DATA_OFFICE, OfficeFiles
from lib.service_client import ServiceClient

ME = pwd.getpwuid(os.geteuid()).pw_name
DOCKER_FILES = Path(__file__).resolve().parents[2] / "agents_data_backend" / "docker" / "docker_files"


def node_runs_typescript() -> bool:
    node = shutil.which("node")
    if node is None or not (DOCKER_FILES / "node_modules" / "graphql").is_dir():
        return False
    major = subprocess.run([node, "--version"], capture_output=True, text=True, check=False).stdout.lstrip("v").split(".")[0]
    return major.isdigit() and int(major) >= 23


class DataOfficeCase(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "office"
        self.files = OfficeFiles(self.directory, DATA_OFFICE)
        self.keys = KeysService(self.files, ME, effective_uid=lambda: 0, root_account=ME)
        self.keys.init()

    def commands(self, client: ServiceClient | None = None) -> AppService:
        human = HumanClient(self.files, client or ServiceClient({}), effective_uid=lambda: 0)
        return AppService(self.keys, RightsService(self.files, human), RoomsService(self.files, human), AnnouncementsService(human))


class ServedOfficeCase(DataOfficeCase):
    SERVICES = ("app-office",)

    @classmethod
    def setUpClass(cls) -> None:
        if not node_runs_typescript():
            raise unittest.SkipTest("needs Node.js 23 or newer and installed packages")

    def setUp(self) -> None:
        super().setUp()
        processes = {name: self._serve(name) for name in self.SERVICES}
        addresses = {}
        for name, process in processes.items():
            port = process.stdout.readline().strip()
            self.assertTrue(port, f"{name} did not start")
            addresses[name] = f"http://127.0.0.1:{port}"
        # A request sealed in the very second in which the service started does not count, so this clock is a little ahead.
        self.client = ServiceClient(addresses, clock=lambda: time.time() + 2)

    def _serve(self, name: str) -> subprocess.Popen[str]:
        process = subprocess.Popen(
            ["node", "--no-warnings", "--conditions=development", str(DOCKER_FILES / name / "tests" / "serve.ts"), str(self.directory)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.stdin.close)
        return process
