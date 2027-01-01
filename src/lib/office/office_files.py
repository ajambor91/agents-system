"""Read-only view of an office's directory.

  rules.json            hard barrier and basic rights; written by a human, read when a process starts
  keys.json             public keys
  bans.json             bans
  rooms.json            rooms of the forum; only the data office has them
  grants/<account>/     sealed authorizations, one file each
  <keys>/<name>.key     private keys, each readable only by the account whose process signs with it

The directory lies outside APP_CONFIG_DIR and APP_DATA_DIR, because the system
user may write there and could then replace any file in it.
"""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lib.authorization import Ban, BasicRight, ConfigurationInvalid, HardBarrier, KeyRegistry, SigningKey

from .layout import IPC_OFFICE, OfficeLayout

RULES_FILE = "rules.json"
KEYS_FILE = "keys.json"
BANS_FILE = "bans.json"
ROOMS_FILE = "rooms.json"
GRANTS_DIRECTORY = "grants"
MAX_FILE_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class Rules:
    barrier: HardBarrier
    basic_rights: tuple[BasicRight, ...]


class OfficeFiles:
    """Every file must belong to root or to this very process and be writable by nobody else."""

    def __init__(self, directory: str | Path, layout: OfficeLayout = IPC_OFFICE) -> None:
        self.directory = Path(directory)
        self.layout = layout
        self.rules_path = self.directory / layout.public / RULES_FILE
        self.keys_path = self.directory / layout.public / KEYS_FILE
        self.bans_path = self.directory / layout.registry / BANS_FILE
        self.rooms_path = self.directory / layout.registry / ROOMS_FILE
        self.grants_directory = self.directory / layout.registry / GRANTS_DIRECTORY

    def rules_document(self) -> dict[str, Any]:
        """As it is written, for a change that keeps the rest."""
        document = self._document(self.rules_path, "rules", {"hard_barrier", "basic_rights"})
        return {"hard_barrier": document["hard_barrier"], "basic_rights": document["basic_rights"]}

    def rules(self) -> Rules:
        document = self.rules_document()
        if not isinstance(document["basic_rights"], list):
            raise ConfigurationInvalid("basic_rights must be a list")
        return Rules(HardBarrier(document["hard_barrier"]), tuple(map(BasicRight.from_mapping, document["basic_rights"])))

    def keys(self) -> KeyRegistry:
        return KeyRegistry(self._entries(self.keys_path, "keys"))

    def bans(self) -> list[Ban]:
        return [Ban.from_mapping(entry) for entry in self._entries(self.bans_path, "bans")]

    def rooms(self) -> list[dict[str, Any]]:
        """To be shown; the services judge for themselves whether a room is well described."""
        return self._entries(self.rooms_path, "rooms")

    def grants(self, account: str) -> Iterator[tuple[str, Any]]:
        """(file name, sealed authorization) of one account. The seals are not checked here."""
        directory = self.grants_directory / account
        try:
            names = sorted(os.listdir(directory))
        except FileNotFoundError:
            return
        self._check_directory(directory)
        for name in names:
            if name.endswith(".json") and not name.startswith("."):
                try:
                    yield name, self._json(directory / name)
                except FileNotFoundError:
                    continue  # revoked in this very moment

    def accounts_with_grants(self) -> list[str]:
        return sorted(entry.name for entry in self.grants_directory.iterdir() if entry.is_dir())

    def signing_key(self, name: str, directory: str | None = None) -> SigningKey:
        path = self.key_path(name, directory)
        return SigningKey.from_text(self._read(path, forbidden_mode=0o077).decode("ascii", errors="replace"))

    def key_path(self, name: str, directory: str | None = None) -> Path:
        """directory: the office's own keys unless another one is named."""
        return self.directory / (self.layout.private if directory is None else directory) / f"{name}.key"

    def _entries(self, path: Path, field: str) -> list[Any]:
        entries = self._document(path, field, {field})[field]
        if not isinstance(entries, list):
            raise ConfigurationInvalid(f"{path}: {field} must be a list")
        return entries

    def _document(self, path: Path, content: str, fields: set[str]) -> dict[str, Any]:
        kind = f"{self.layout.name}-{content}"
        document = self._json(path)
        if not isinstance(document, dict) or set(document) != {"schema_version", "kind", *fields}:
            raise ConfigurationInvalid(f"{path}: needs exactly schema_version, kind, {', '.join(sorted(fields))}")
        if document["schema_version"] != 1 or document["kind"] != kind:
            raise ConfigurationInvalid(f"{path}: not a {kind} document of version 1")
        return document

    def _json(self, path: Path) -> Any:
        try:
            return json.loads(self._read(path, forbidden_mode=0o022).decode("utf-8"))
        except (ValueError, RecursionError) as exc:
            if isinstance(exc, ConfigurationInvalid):
                raise
            raise ConfigurationInvalid(f"{path}: not JSON: {exc}") from exc

    def _read(self, path: Path, *, forbidden_mode: int) -> bytes:
        self._check_directory(self.directory)
        self._check_directory(path.parent)
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as stream:
            self._check(path, os.fstat(descriptor), stat.S_ISREG, forbidden_mode)
            content = stream.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise ConfigurationInvalid(f"{path}: too large")
        return content

    def _check_directory(self, path: Path) -> None:
        self._check(path, os.lstat(path), stat.S_ISDIR, 0o022)

    @staticmethod
    def _check(path: Path, status: os.stat_result, is_expected: Any, forbidden_mode: int) -> None:
        if not is_expected(status.st_mode):
            raise ConfigurationInvalid(f"{path}: wrong kind of file")
        if status.st_uid not in (0, os.geteuid()):
            raise ConfigurationInvalid(f"{path}: must belong to root")
        if stat.S_IMODE(status.st_mode) & forbidden_mode:
            raise ConfigurationInvalid(f"{path}: too open: {stat.S_IMODE(status.st_mode):04o}")
