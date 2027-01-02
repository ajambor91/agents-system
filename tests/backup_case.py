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
        self.init_data_office()
        self.key = self.data_office / "private/office.key"
        self.stack = self.make_stack()

    def init_data_office(self) -> None:
        KeysService(OfficeFiles(self.data_office, DATA_OFFICE), ME, effective_uid=lambda: 0, root_account=ME).init()

    def runner(self, argv, **kwargs):
        completed = super().runner(argv, **kwargs)
        # What the command itself would do as root.
        if argv[1:4] == ["-m", "agents_data_office", "init"] and hasattr(self, "data_office"):
            self.init_data_office()
        return completed

    def forget_services(self) -> set[str]:
        """Make the office as old as one from before these services had their names. Gives the files that they need."""
        secrets = self.data_office / "secrets"
        needed = {path.relative_to(secrets).as_posix() for path in secrets.rglob("*") if path.is_file()}
        for path in (secrets / "mongodb/silva_rerum.password", secrets / "silva_rerum_cancellaria/mongo.url"):
            path.unlink()
        (secrets / "authorization_officium").rename(secrets / "app-office")
        return needed

    def make_stack(self):
        raise NotImplementedError

    def backup(self, *extra: str) -> dict:
        arguments = lifecycle_parser(InstallerMode.BACKUP).parse_args(["--yes", *extra])
        return Backup(installer=self.installer, stack=self.stack).execute(arguments)

    def restore(self, directory: str) -> dict:
        arguments = lifecycle_parser(InstallerMode.RESTORE).parse_args(["--yes", "--backup", str(directory)])
        return Restore(installer=self.installer, stack=self.stack).execute(arguments)
