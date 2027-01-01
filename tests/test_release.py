"""Numbered releases: one number everywhere, and an installation that holds exactly what the tag holds."""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests.installer_case import ROOT, InstalledCase
from agents_system_cli.app import Console
from agents_system_cli.app.services.installed_version import installed_version
from install.src.deployment import RELEASES, Deployment
from install.src.enums import InstallerMode
from install.src.errors import InstallationError
from install.src.installer import Installer
from install.src.journal import InstallJournal
from install.src.reinstaller import Reinstaller
from install.src.shared import lifecycle_parser
from install.src.shared.release import RELEASE_NAME, release_of
from install.src.uninstaller import Uninstaller

TEST_SHARDS = 3
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()


class ReleaseTests(InstalledCase):
    def setUp(self) -> None:
        super().setUp()
        self.repository = self.base / "repository"
        self.repository.mkdir()
        for name in ("src", "install", "resources", "internal_scripts", "host_scripts"):
            shutil.copytree(ROOT / name, self.repository / name, symlinks=True,
                            ignore=shutil.ignore_patterns("node_modules", "__pycache__", ".env"))
        shutil.copy2(ROOT / "VERSION", self.repository)
        (self.repository / "link").symlink_to("/nowhere/at/all")
        self.git("init", "--quiet", "--initial-branch", "main")
        self.commit()
        self.git("tag", VERSION)
        self.started = []

    def git(self, *arguments: str) -> str:
        identity = ("-c", "user.name=test", "-c", "user.email=test@localhost", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false")
        return subprocess.run(["git", *identity, "-C", str(self.repository), *arguments],
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self) -> None:
        self.git("add", "--all")
        self.git("commit", "--quiet", "--message", "x")

    def release_installer(self, argv, **kwargs):
        """The installer of the release would need root, so it runs here, from the same files, on the same mocked host."""
        if not str(argv[2]).endswith("install/src/__main__.py"):
            return self.runner(argv, **kwargs)
        tree, operation = Path(argv[2]).parents[2], argv[3]
        self.started.append((tree, operation))
        if operation != "reinstall":
            return subprocess.CompletedProcess(argv, 0, "{}", "")
        try:
            result = self.reinstall(tree)
        except InstallationError:
            return subprocess.CompletedProcess(argv, 1, "", "")
        return subprocess.CompletedProcess(argv, 0, json.dumps(result), "")

    def reinstall(self, source: Path):
        installer = Installer(source, environment={}, effective_uid=0, runner=self.runner, unit_root=self.units,
                              system_root=self.system_root, socket_answers=lambda path: True)
        with patch.object(installer, "_prepare_account", return_value=(os.getuid(), os.getgid())):
            return Reinstaller(installer=installer).execute(lifecycle_parser(InstallerMode.REINSTALL).parse_args(["--yes"]))

    def deploy(self, release: str = VERSION):
        installer = Installer(self.repository, environment={}, effective_uid=0, runner=self.release_installer)
        arguments = lifecycle_parser(InstallerMode.DEPLOY).parse_args(["--yes", "--release", release])
        return Deployment(installer=installer).execute(arguments)

    def test_a_deployment_holds_the_tagged_files_and_says_which_they_are(self) -> None:
        readme = self.repository / "src/agents_shell/README.md"
        tagged = readme.read_bytes()
        readme.write_text("changed after the release")
        self.commit()
        readme.write_text("not even committed")
        (self.repository / "src/unknown.py").write_text("")
        result = self.deploy()
        installed = self.config.install_dir
        self.assertEqual((installed / "src/agents_shell/README.md").read_bytes(), tagged)
        self.assertFalse((installed / "src/unknown.py").exists())
        commit = self.git("rev-parse", VERSION)
        self.assertEqual(result["release"], {"version": VERSION, "commit": commit, "released": True, "modified": False})
        self.assertEqual(installed_version(installed), f"agents-system {VERSION} (commit {commit[:7]})")

    def test_a_reinstallation_uses_the_directory_it_was_started_from(self) -> None:
        self.deploy()
        release = self.started[0][0]
        # The command installed on the host lies in the installation, which is no source: it repeats the release.
        self.assertTrue(self.reinstall(self.config.install_dir)["release"]["released"])
        self.assertEqual(InstallJournal.latest("agents-system").state["configuration"]["package_dir"], str(release))
        # The script of a repository installs that repository, not the release from before.
        (self.repository / "src/unknown.py").write_text("")
        result = self.reinstall(self.repository)
        self.assertTrue((self.config.install_dir / "src/unknown.py").is_file())
        self.assertEqual((result["release"]["released"], result["release"]["modified"]), (False, True))
        self.assertRegex(installed_version(self.config.install_dir), r"\(commit [0-9a-f]{7} ze zmianami, poza wydaniem\)$")

    def test_without_an_installation_the_release_is_installed(self) -> None:
        Uninstaller(installer=self.installer).execute(lifecycle_parser(InstallerMode.UNINSTALL).parse_args(["--yes"]))
        self.deploy()
        self.assertEqual([operation for _, operation in self.started], ["install"])

    def test_a_wrong_release_changes_nothing(self) -> None:
        self.git("tag", "9.9.9")
        (self.repository / "install/deploy.sh").unlink()
        self.commit()
        self.git("tag", "0.0.1")
        before = len(self.journals)
        for release, message in (("7.7.7", "git fetch --tags"), ("9.9.9", f"wskazuje wersję {VERSION}"), ("0.0.1", "zanim system"),
                                 ("main", "postać 1.2.3"), ("../x", "postać 1.2.3"), ("--all", "postać 1.2.3")):
            with self.subTest(release), self.assertRaisesRegex(InstallationError, re.escape(message)):
                self.installer = Installer(self.repository, environment={}, effective_uid=0, runner=self.release_installer)
                arguments = lifecycle_parser(InstallerMode.DEPLOY).parse_args(["--yes", f"--release={release}"])
                Deployment(installer=self.installer).execute(arguments)
        self.assertEqual((self.started, len(self.journals)), ([], before))
        self.assertEqual(list((InstallJournal.directory("agents-system") / RELEASES).iterdir()), [])

    def test_a_failed_deployment_is_an_error_and_the_old_version_stays(self) -> None:
        before = (self.config.install_dir / "release.json").read_bytes()
        self.fail_restart = True
        with self.assertRaisesRegex(InstallationError, "nie wdrożono"):
            self.deploy()
        self.assertEqual((self.config.install_dir / "release.json").read_bytes(), before)

    def test_releases_that_no_journal_needs_are_deleted(self) -> None:
        releases = InstallJournal.private_directory("agents-system") / RELEASES
        (releases / "0.0.9-abandoned").mkdir(parents=True)
        self.deploy()
        self.assertEqual([path.name for path in releases.iterdir()], [self.started[0][0].name])

    def test_what_is_called_a_release(self) -> None:
        def state():
            release = release_of(self.repository, subprocess.run)
            return release["released"], release["modified"]

        self.assertEqual(state(), (True, False))
        (self.repository / "new").write_text("")
        self.assertEqual(state(), (False, True))
        self.commit()
        self.assertEqual(state(), (False, False))
        shutil.rmtree(self.repository / ".git")
        self.assertEqual(release_of(self.repository, subprocess.run), {"version": VERSION, "commit": None, "released": False, "modified": None})


class VersionTests(InstalledCase):
    def setUp(self) -> None:
        pass

    def test_one_number_everywhere(self) -> None:
        self.assertRegex(VERSION, f"^{RELEASE_NAME.pattern}$")
        self.assertEqual(json.loads((ROOT / "manifest.json").read_text())["version"], VERSION)
        for language, unreleased in (("pl", "Niewydane"), ("en", "Unreleased")):
            chapters = re.findall(r"^## (.+)$", (ROOT / f"docs/{language}/changelog.md").read_text(encoding="utf-8"), re.MULTILINE)
            newest = next(chapter for chapter in chapters if chapter != unreleased)
            self.assertRegex(newest, rf"^{re.escape(VERSION)} \(\d{{4}}-\d\d-\d\d\)$", language)

    def test_the_console_tells_its_version_without_any_settings(self) -> None:
        output = io.StringIO()
        with patch("agents_system_cli.app.console.get_config", side_effect=AssertionError), redirect_stdout(output):
            self.assertEqual(Console.main(["--version"]), 0)
        self.assertTrue(output.getvalue().startswith(f"agents-system {VERSION}"))
