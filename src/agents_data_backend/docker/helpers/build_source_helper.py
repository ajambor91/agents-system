from __future__ import annotations

import hashlib
from pathlib import Path

from docker.utils.build import exclude_paths


class BuildSourceHelper:
    """What an image is built from, as one value that changes with any file of the build context."""

    @staticmethod
    def fingerprint(context: Path, dockerfile: str | None) -> str | None:
        """None for a context that is not a directory here; .dockerignore applies as in the build itself."""
        if not context.is_dir():
            return None
        ignore = context / ".dockerignore"
        lines = [line.strip() for line in ignore.read_text(encoding="utf-8").splitlines()] if ignore.is_file() else []
        patterns = [line for line in lines if line and not line.startswith("#")]
        digest = hashlib.sha256()
        for name in sorted(exclude_paths(str(context), patterns, dockerfile=dockerfile or "Dockerfile")):
            path = context / name
            if path.is_symlink():
                content = str(path.readlink()).encode()
            elif path.is_file():
                content = path.read_bytes()
            else:
                continue
            digest.update(f"{name}\0{hashlib.sha256(content).hexdigest()}\n".encode())
        return digest.hexdigest()
