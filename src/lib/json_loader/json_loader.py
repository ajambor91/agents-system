"""UTF-8 JSON file and string reading, without domain validation."""
from __future__ import annotations

import logging

import json
import os
from pathlib import Path
import stat
import tempfile
from typing import Any


LOGGER = logging.getLogger(__name__)


class JsonLoader:
    @staticmethod
    def load(path: str | Path) -> Any:
        LOGGER.debug('Reading JSON document path=%s', path)
        with Path(path).open('r', encoding='utf-8') as stream:
            return json.load(stream)

    @staticmethod
    def loads(content: str | bytes | bytearray) -> Any:
        return json.loads(content)

    @staticmethod
    def getJsonFileContent(file_path: str | Path) -> Any:
        """Existing JSON API; callers can use load() when null is valid."""
        value = JsonLoader.load(file_path)
        if value is None:
            raise RuntimeError('Failed to load data from file')
        return value

    @staticmethod
    def save_file(content: dict[str, Any], path: str | Path) -> bool:
        """Replace the file atomically; a failed write leaves the old one. Mode and owner are kept."""
        target = Path(path).resolve()
        text = json.dumps(content, indent=2, ensure_ascii=False)
        previous = target.stat() if target.exists() else None
        descriptor, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(text)
                stream.flush()
                if previous is None:
                    os.fchmod(stream.fileno(), 0o666 & ~JsonLoader._umask())
                else:
                    os.fchmod(stream.fileno(), stat.S_IMODE(previous.st_mode))
                    if os.geteuid() == 0:
                        os.fchown(stream.fileno(), previous.st_uid, previous.st_gid)
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
        return True

    @staticmethod
    def _umask() -> int:
        """Read, not set and restored: that would give files of other threads the wrong mode."""
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("Umask:"):
                return int(line.split()[1], 8)
        return 0o077
