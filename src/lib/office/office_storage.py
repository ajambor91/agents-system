"""Writes the files OfficeFiles reads."""
from __future__ import annotations

import fcntl
import json
import os
import pwd
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from lib.authorization import PublicKey, SigningKey

from .office_files import OfficeFiles

JOURNAL_FILE = "journal.jsonl"
LOCK_FILE = ".lock"
DIRECTORY_MODE = 0o755
PUBLIC_MODE = 0o644
PRIVATE_MODE = 0o400


class OfficeStorage:
    """Files are replaced whole, so a runtime never reads half of one."""

    def __init__(self, files: OfficeFiles) -> None:
        self._files = files
        self.directory = files.directory

    @contextmanager
    def locked(self) -> Iterator[None]:
        """One change at a time; two commands would otherwise overwrite each other's bans."""
        descriptor = os.open(self.directory / LOCK_FILE, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            yield
        finally:
            os.close(descriptor)

    def create_directories(self, *more: str) -> None:
        """The office's own directories and, inside it, the named ones."""
        layout = self._files.layout
        for name in ("", layout.public, layout.registry, layout.private, *more):
            self._create_directory(self.directory / name)
        self._create_directory(self._files.grants_directory)

    @staticmethod
    def _create_directory(path: Path) -> None:
        path.mkdir(exist_ok=True)
        path.chmod(DIRECTORY_MODE)

    def write_rules(self, rules: dict[str, Any]) -> None:
        self._write_document(self._files.rules_path, "rules", rules)

    def write_keys(self, keys: list[PublicKey]) -> None:
        self._write_document(self._files.keys_path, "keys", {"keys": [key.to_mapping() for key in keys]})

    def write_bans(self, bans: list[dict[str, Any]]) -> None:
        self._write_document(self._files.bans_path, "bans", {"bans": bans})

    def write_rooms(self, rooms: list[dict[str, Any]]) -> None:
        self._write_document(self._files.rooms_path, "rooms", {"rooms": rooms})

    def write_signing_key(self, name: str, key: SigningKey, account: str, directory: str | None = None) -> None:
        """Readable only by the account whose process signs with it."""
        self._write(self._files.key_path(name, directory), key.to_text().encode("ascii"), PRIVATE_MODE, pwd.getpwnam(account).pw_uid)

    def write_grant(self, account: str, grant_id: str, sealed: dict[str, str]) -> None:
        directory = self._files.grants_directory / account
        self._create_directory(directory)
        self._write_json(directory / f"{grant_id}.json", sealed)

    def delete_grant(self, account: str, grant_id: str) -> None:
        (self._files.grants_directory / account / f"{grant_id}.json").unlink()

    def append_journal(self, entry: dict[str, Any]) -> None:
        descriptor = os.open(self.directory / JOURNAL_FILE,
                             os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descriptor, "ab") as stream:
            stream.write((json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())

    def _write_document(self, path: Path, content: str, fields: dict[str, Any]) -> None:
        self._write_json(path, {"schema_version": 1, "kind": f"{self._files.layout.name}-{content}", **fields})

    def _write_json(self, path: Path, document: Any) -> None:
        self._write(path, (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), PUBLIC_MODE)

    @staticmethod
    def _write(path: Path, content: bytes, mode: int, owner: int | None = None) -> None:
        temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
        try:
            # 0600 until the content and the owner are in place.
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(content)
                if owner is not None:
                    os.fchown(stream.fileno(), owner, -1)
                os.fchmod(stream.fileno(), mode)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
