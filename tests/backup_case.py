"""An installation with both offices filled, for the tests of backups."""
from __future__ import annotations

import os
import pwd

from agents_data_office.app.services import KeysService
from install.src.backup import Backup
from install.src.enums import InstallerMode
from install.src.restore import Restore
from install.src.shared import lifecycle_parser
from lib.office import DATA_OFFICE, OfficeFiles
from tests.installer_case import InstalledCase

ME = pwd.getpwuid(os.geteuid()).pw_name


class BackupCase(InstalledCase):
    def setUp(self) -> None:
        super().setUp()
        self.ipc_office, self.data_office = self.offices()
        (self.ipc_office / "grants/mimir").mkdir(parents=True)
        self.grant = self.ipc_office / "grants/mimir/g-1.json"
        self.grant.write_text("the right of Mimir")
        self.grant.chmod(0o644)
        KeysService(OfficeFiles(self.data_office, DATA_OFFICE), ME, effective_uid=lambda: 0, root_account=ME).init()
        self.key = self.data_office / "private/office.key"
        self.stack = self.make_stack()

    def make_stack(self):
        raise NotImplementedError

    def backup(self, *extra: str) -> dict:
        arguments = lifecycle_parser(InstallerMode.BACKUP).parse_args(["--yes", *extra])
        return Backup(installer=self.installer, stack=self.stack).execute(arguments)

    def restore(self, directory: str) -> dict:
        arguments = lifecycle_parser(InstallerMode.RESTORE).parse_args(["--yes", "--backup", str(directory)])
        return Restore(installer=self.installer, stack=self.stack).execute(arguments)
