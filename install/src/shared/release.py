"""Which release is being installed: its number, its commit and whether it is exactly the tagged one."""
from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..errors import InstallationError

VERSION_FILE = "VERSION"
# Written into the installed application, where `asystem --version` reads it.
RELEASE_FILE = "release.json"
RELEASE_NAME = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


def version_of(source: Path) -> str:
    version = (source / VERSION_FILE).read_text(encoding="utf-8").strip()
    if not RELEASE_NAME.fullmatch(version):
        raise InstallationError(f"Nieprawidłowy numer wersji w {source / VERSION_FILE}: {version!r}")
    return version


def git(source: Path, *arguments: str) -> list[str]:
    """Root reads a repository that belongs to somebody else, which git refuses unless it is named."""
    return ["git", "-c", f"safe.directory={source}", "--no-optional-locks", "-C", str(source), *arguments]


def release_of(source: Path, runner: Callable[..., subprocess.CompletedProcess[str]]) -> dict[str, Any]:
    """{"version", "commit", "released", "modified"}; the commit is None when the source is not a repository."""
    if not (source / ".git").exists():
        stamp = source / RELEASE_FILE
        if stamp.is_file():
            return json.loads(stamp.read_text(encoding="utf-8"))
        return {"version": version_of(source), "commit": None, "released": False, "modified": None}

    def ask(*arguments: str) -> str | None:
        try:
            answer = runner(git(source, *arguments), check=False, capture_output=True, text=True)
        except FileNotFoundError:  # no git on this computer
            return None
        return answer.stdout.strip() if answer.returncode == 0 else None

    version, commit, changes = version_of(source), ask("rev-parse", "HEAD"), ask("status", "--porcelain")
    modified = None if changes is None else bool(changes)
    tags = (ask("tag", "--points-at", "HEAD") or "").splitlines()
    return {"version": version, "commit": commit, "released": version in tags and modified is False, "modified": modified}
