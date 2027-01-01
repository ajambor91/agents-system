"""What `asystem --version` says: the release, its commit and whether it is exactly that release."""
from __future__ import annotations

import json
from pathlib import Path

# The installer writes release.json; a working copy used directly (mode dev) has only VERSION.
APPLICATION = Path(__file__).resolve().parents[4]


def installed_version(application: Path = APPLICATION) -> str:
    try:
        release = json.loads((application / "release.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return f"agents-system {(application / 'VERSION').read_text(encoding='utf-8').strip()} (kopia robocza)"
    commit = [f"commit {release['commit'][:7]}{' ze zmianami' if release['modified'] else ''}"] if release["commit"] else []
    details = commit + ([] if release["released"] else ["poza wydaniem"])
    return f"agents-system {release['version']}" + (f" ({', '.join(details)})" if details else "")
