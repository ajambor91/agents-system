"""One backup on the disk: a directory of root with the files of both offices, the databases and their checksums."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..errors import InstallationError
from .operations import atomic_json
from .stack import DATABASES, MEMORY_PREFIX

MANIFEST = "backup.json"
KIND = "agents-system-backup"
SCHEMA_VERSION = 1
# In the order of OFFICES.
OFFICE_FILES = ("ipc-office.tar", "data-office.tar")
_ARCHIVE = ".archive"
# The names come from the manifest of a backup, so only those that an account could have are taken.
_MEMORY_FILE = re.compile(rf"{MEMORY_PREFIX}[a-z_][a-z0-9_-]{{0,31}}{re.escape(_ARCHIVE)}")


def database_file(database: str) -> str:
    return f"{database}{_ARCHIVE}"


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pack(directory: Path, target: Path) -> None:
    def wanted(member: tarfile.TarInfo) -> tarfile.TarInfo | None:
        # The lock and half-written files belong to the running office.
        return None if member.name.rpartition("/")[2] == ".lock" or member.name.endswith(".tmp") else member

    with tarfile.open(target, "x") as archive:
        archive.add(directory, arcname=".", filter=wanted)


def unpack(source: Path, directory: Path) -> None:
    """Replace the directory whole. Accounts are found by name: their numbers may differ on another computer."""
    directory.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(4)
    restored, previous = (directory.with_name(f".{directory.name}.{token}.{name}") for name in ("new", "old"))
    try:
        restored.mkdir(mode=0o700)
        with tarfile.open(source) as archive:
            archive.extractall(restored, filter="tar")
        if directory.exists():
            directory.rename(previous)
        restored.rename(directory)
    finally:
        if previous.exists() and not directory.exists():
            previous.rename(directory)
        for leftover in (restored, previous):
            if leftover.exists():
                shutil.rmtree(leftover)


class StoredBackup:
    def __init__(self, directory: Path, manifest: dict[str, Any]) -> None:
        self.directory = directory
        self.manifest = manifest

    def part(self, name: str) -> Path:
        return self.directory / name

    @property
    def databases(self) -> list[str]:
        return [name.removesuffix(_ARCHIVE) for name in self.manifest["sha256"] if name.endswith(_ARCHIVE)]

    @staticmethod
    def new_directory(parent: Path, app_name: str) -> Path:
        """Unfinished until seal() renames it."""
        name = f"{app_name}-backup_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}_{secrets.token_hex(2)}"
        directory = parent / f".{name}.partial"
        directory.mkdir(mode=0o700)
        return directory

    @classmethod
    def seal(cls, directory: Path, databases: list[str], release: dict[str, Any] | None) -> "StoredBackup":
        names = (*OFFICE_FILES, *map(database_file, databases))
        for name in names:
            (directory / name).chmod(0o600)
            with (directory / name).open("rb") as stream:
                os.fsync(stream.fileno())
        manifest = {
            "schema_version": SCHEMA_VERSION, "kind": KIND, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "release": release, "sha256": {name: _sha256(directory / name) for name in names},
        }
        atomic_json(directory / MANIFEST, manifest, mode=0o600)
        finished = directory.with_name(directory.name.removeprefix(".").removesuffix(".partial"))
        directory.rename(finished)
        return cls(finished, manifest)

    @classmethod
    def open(cls, directory: Path) -> "StoredBackup":
        if not directory.is_absolute() or directory.is_symlink() or not directory.is_dir():
            raise InstallationError(f"Nie ma takiej kopii: {directory}; podaj pełną ścieżkę jej katalogu")
        metadata = directory.lstat()
        # Whoever could write here could give themselves any right.
        if metadata.st_uid != os.geteuid() or stat.S_IMODE(metadata.st_mode) & 0o077:
            raise InstallationError(f"Katalog kopii musi należeć do roota i być zamknięty dla innych (0700): {directory}")
        try:
            manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
            sums = manifest["sha256"]
            is_ours = manifest["kind"] == KIND and manifest["schema_version"] == SCHEMA_VERSION
            always = {*OFFICE_FILES, *map(database_file, DATABASES)}
            # Who has notes differs from one backup to another; one made before there were any has none.
            is_complete = always <= set(sums) and all(_MEMORY_FILE.fullmatch(name) for name in set(sums) - always)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise InstallationError(f"To nie jest kopia zapasowa systemu: {directory}") from exc
        if not is_ours or not is_complete:
            raise InstallationError(f"Tej kopii nie umie odczytać ta wersja systemu: {directory}")
        for name, expected in sums.items():
            path = directory / name
            if path.is_symlink() or not path.is_file() or _sha256(path) != expected:
                raise InstallationError(f"Kopia jest uszkodzona: {path}")
        return cls(directory, manifest)
