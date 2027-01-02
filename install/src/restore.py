"""Bring back the rights, keys, bans, letters and notes of one backup, or leave everything as it was."""
from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .backup import Backup, office_directories
from .enums import InstallerMode
from .errors import InstallationError
from .installer import Installer
from .models import InstallConfiguration
from .parent import InstallerParent
from .shared.lifecycle import active_installation, require_root
from .shared.offices import complete_offices
from .shared.stack import DATABASE, Stack
from .shared.stored_backup import OFFICE_FILES, StoredBackup, database_file, unpack


class Restore(InstallerParent):
    operation = InstallerMode.RESTORE

    def __init__(self, *, installer: Installer | None = None, stack: Stack | None = None, **installer_options: Any) -> None:
        self.installer = installer or Installer(**installer_options)
        self.stack = stack or Stack(self.installer.runner)

    def execute(self, arguments: argparse.Namespace) -> dict[str, Any]:
        self.require_yes(arguments)
        require_root(self.installer.effective_uid)
        configuration, values = active_installation(self.installer, verbose=arguments.verbose)
        backup = StoredBackup.open(Path(arguments.backup))
        running = self.stack.running()
        before = Backup(installer=self.installer, stack=self.stack).save(configuration.app_name, configuration.install_dir, values)
        try:
            self._apply(backup, configuration, values, running)
        except (InstallationError, OSError, KeyboardInterrupt) as exc:
            reason = str(exc) or "Przerwano"
            try:
                self._apply(before, configuration, values, running)
            except (InstallationError, OSError) as second:
                raise InstallationError(
                    f"{reason}. Nie udało się też przywrócić poprzedniego stanu: {second}. Usługi mogą stać. "
                    f"Poprzedni stan jest w {before.directory}; odtwórz go: sudo asystem-restore --yes --backup {before.directory}"
                ) from exc
            raise InstallationError(f"{reason}. Wrócił stan sprzed tego polecenia") from exc
        return {
            "status": "restored", "backup": str(backup.directory), "created_at": backup.manifest["created_at"],
            "previous_state": str(before.directory),
            "warning": "Wróciły też prawa odebrane i klucze wymienione po zrobieniu tej kopii. Przejrzyj: "
                       "sudo asystem office list --show oraz sudo asystem data-office list --show",
        }

    def _apply(self, backup: StoredBackup, configuration: InstallConfiguration, values: Mapping[str, str], running: set[str]) -> None:
        units = [unit.name for unit in self.installer._unit_paths(configuration)]
        for unit in reversed(units):
            self.installer._run(["systemctl", "stop", unit])
        # Every container reads the passwords or the rights of the office, whose directories are about to be replaced.
        self.stack.stop(self.stack.running())
        for office, name in zip(office_directories(values, self.installer.system_root), OFFICE_FILES):
            unpack(backup.part(name), office)
        complete_offices(configuration.install_dir, values, self.installer._run, sys.executable, root=self.installer.system_root)
        # At its start the database takes the passwords from the restored files.
        self.stack.start({DATABASE})
        # An agent that wrote its first note after the backup had no memory then.
        for database in set(self.stack.databases()) - set(backup.databases):
            self.stack.drop(database)
        for database in backup.databases:
            self.stack.replace(database, backup.part(database_file(database)))
        self.stack.start(running - {DATABASE})
        for unit in units:
            self.installer._run(["systemctl", "start", unit])
        self.installer._await_services(configuration, values)
