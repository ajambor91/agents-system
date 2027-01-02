"""Save the rights, keys, bans, letters and notes: both offices and the databases."""
from __future__ import annotations

import argparse
import json
import os
import shutil
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .enums import InstallerMode
from .errors import InstallationError
from .installer import Installer
from .parent import InstallerParent
from .shared import absolute
from .shared.lifecycle import active_installation, require_root
from .shared.login_shell import host_path, on_disk
from .shared.offices import OFFICES
from .shared.release import RELEASE_FILE
from .shared.stack import Stack
from .shared.stored_backup import OFFICE_FILES, StoredBackup, database_file, pack

BACKUPS = Path("/var/backups")


class Backup(InstallerParent):
    operation = InstallerMode.BACKUP

    def __init__(self, *, installer: Installer | None = None, stack: Stack | None = None, **installer_options: Any) -> None:
        self.installer = installer or Installer(**installer_options)
        self.stack = stack or Stack(self.installer.runner)

    def execute(self, arguments: argparse.Namespace) -> dict[str, Any]:
        self.require_yes(arguments)
        require_root(self.installer.effective_uid)
        configuration, values = active_installation(self.installer, verbose=arguments.verbose)
        parent = absolute(arguments.directory, "DIRECTORY", must_exist=True) if arguments.directory else None
        backup = self.save(configuration.app_name, configuration.install_dir, values, parent)
        return {
            "status": "saved", "backup": str(backup.directory), "release": backup.manifest["release"],
            "size_bytes": sum(path.stat().st_size for path in backup.directory.iterdir()),
            "warning": "Kopia zawiera klucze i hasła. Zaszyfruj ją, zanim opuści ten komputer.",
        }

    def save(self, app_name: str, install_dir: Path, values: Mapping[str, str], parent: Path | None = None) -> StoredBackup:
        self.stack.require_database()
        directory = StoredBackup.new_directory(parent or self._default_directory(app_name), app_name)
        offices = office_directories(values, self.installer.system_root)
        try:
            # Nobody changes a right, sends a letter or writes a note meanwhile, so the files and the database tell the same story.
            with locked(offices), self.stack.writers_paused():
                for office, name in zip(offices, OFFICE_FILES):
                    pack(office, directory / name)
                databases = self.stack.databases()
                for database in databases:
                    self.stack.dump(database, directory / database_file(database))
            stamp = install_dir / RELEASE_FILE
            return StoredBackup.seal(directory, databases, json.loads(stamp.read_text(encoding="utf-8")) if stamp.is_file() else None)
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise

    def _default_directory(self, app_name: str) -> Path:
        directory = self.installer.system_root / BACKUPS.relative_to("/") / app_name
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.is_symlink() or directory.stat().st_uid != os.geteuid():
            raise InstallationError(f"Katalog kopii musi należeć do roota: {directory}")
        return directory


def office_directories(values: Mapping[str, str], root: Path) -> list[Path]:
    return [on_disk(host_path(values, office.variable), root) for office in OFFICES]


@contextmanager
def locked(offices: list[Path]) -> Iterator[None]:
    """The same locks that the commands of the offices take before a change."""
    from lib.office import OfficeFiles, OfficeStorage
    if not offices:
        yield
        return
    with OfficeStorage(OfficeFiles(offices[0])).locked(), locked(offices[1:]):
        yield
