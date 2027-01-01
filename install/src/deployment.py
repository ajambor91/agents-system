"""Install exactly what a tag of this repository holds, whatever the working directory looks like now."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

from .enums import InstallerMode
from .errors import InstallationError
from .installer import Installer
from .journal import InstallJournal
from .parent import InstallerParent
from .shared.lifecycle import require_root
from .shared.operations import atomic_json
from .shared.release import RELEASE_FILE, RELEASE_NAME, git, version_of

RELEASES = "releases"


class Deployment(InstallerParent):
    operation = InstallerMode.DEPLOY

    def __init__(self, *, installer: Installer | None = None, **installer_options: Any) -> None:
        self.installer = installer or Installer(**installer_options)

    def execute(self, arguments: argparse.Namespace) -> dict[str, Any]:
        self.require_yes(arguments)
        require_root(self.installer.effective_uid)
        release = arguments.release
        if not RELEASE_NAME.fullmatch(release):
            raise InstallationError(f"Numer wydania ma postać 1.2.3, nie {release!r}")
        app_name = self.installer.app_name
        standing = InstallJournal.standing(app_name)
        is_installed = standing is not None and standing.state.get("outputs", {}).get("status") != "uninstalled"
        tree = self._export(release, InstallJournal.private_directory(app_name) / RELEASES)
        # The release installs itself: its own installer knows what it is made of.
        command = [sys.executable, "-B", str(tree / "install/src/__main__.py"), "reinstall" if is_installed else "install", "--yes",
                   *(["--verbose"] if arguments.verbose else [])]
        completed = self.installer.runner(command, check=False, stdout=subprocess.PIPE, text=True)
        if completed.returncode != 0:
            raise InstallationError(f"Wydania {release} nie wdrożono; powód jest powyżej")
        self._prune(app_name)
        return json.loads(completed.stdout)

    def _export(self, release: str, releases: Path) -> Path:
        """The tagged files in a directory of root: later changes in the repository do not reach them."""
        source = self.installer.package_dir
        if not (source / ".git").exists():
            raise InstallationError("Wydania są znacznikami repozytorium; uruchom ./install/deploy.sh z jego katalogu")
        found = self.installer.runner(git(source, "rev-parse", "--verify", "--quiet", f"refs/tags/{release}^{{commit}}"),
                                      check=False, capture_output=True, text=True)
        if found.returncode != 0:
            raise InstallationError(f"W tym repozytorium nie ma wydania {release}; pobierz znaczniki: git fetch --tags")
        commit = found.stdout.strip()
        releases.mkdir(mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=releases, prefix=".") as temporary:
            archive, tree = Path(temporary) / "release.tar", Path(temporary) / "tree"
            with archive.open("wb") as stream:
                packed = self.installer.runner(git(source, "archive", "--format=tar", commit), check=False, stdout=stream, stderr=subprocess.PIPE)
            if packed.returncode != 0:
                raise InstallationError(f"Nie można odczytać wydania {release}: {packed.stderr.decode(errors='replace').strip()}")
            with tarfile.open(archive) as files:
                files.extractall(tree, filter="tar")  # Not "data": the repository may hold a link to an absolute path.
            if not (tree / "install/deploy.sh").is_file():
                raise InstallationError(f"Wydanie {release} powstało, zanim system umiał wdrażać wydania")
            if version_of(tree) != release:
                raise InstallationError(f"Znacznik {release} wskazuje wersję {version_of(tree)}")
            atomic_json(tree / RELEASE_FILE, {"version": release, "commit": commit, "released": True, "modified": False})
            target = releases / f"{release}-{commit[:12]}"
            if target.exists():
                shutil.rmtree(target)
            tree.rename(target)
        return target

    @staticmethod
    def _prune(app_name: str) -> None:
        """A release stays as long as a journal may still need it."""
        needed = {journal.state["configuration"].get("package_dir") for journal in InstallJournal.all(app_name)}
        for path in (InstallJournal.directory(app_name) / RELEASES).iterdir():
            if str(path) not in needed:
                shutil.rmtree(path)
