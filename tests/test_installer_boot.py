"""The installation after a boot, after an unclean removal and after an interrupted operation."""
from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.installer_case import InstalledCase
from install.src.consts import KEPT_JOURNALS, MARKER_NAME, RUNTIME_UNITS, RUNTIME_UNIT_SOCKETS
from install.src.enums import InstallerMode
from install.src.errors import InstallationError
from install.src.installer import answers
from install.src.journal import InstallJournal
from install.src.reinstaller import Reinstaller
from install.src.rollback import InstallationRollback
from install.src.shared import lifecycle_parser
from install.src.shared.runtime_directories import rule_text, runtime_directories, validate_runtime_directory
from install.src.uninstaller import Uninstaller

TEST_SHARDS = 4


class BootTests(InstalledCase):
    def setUp(self):
        super().setUp()
        self.rule = self.system_root / "etc/tmpfiles.d/agents-system.conf"
        self.directories = [Path(f"{self.config.runtime_dir}{suffix}") for suffix in ("", "-shell", "-services")]

    def without_journal(self, mode, *extra):
        return lifecycle_parser(mode).parse_args(["--yes", *extra])

    def reinstall(self, *extra):
        with patch.object(self.installer, "_prepare_account", return_value=(os.getuid(), os.getgid())):
            return Reinstaller(installer=self.installer).execute(self.without_journal(InstallerMode.REINSTALL, *extra))

    def uninstall(self, *extra):
        return Uninstaller(installer=self.installer).execute(self.without_journal(InstallerMode.UNINSTALL, *extra))

    def leave_socket(self, directory):
        with closing(socket.socket(socket.AF_UNIX)) as server:
            server.bind(str(directory / "left.sock"))

    def test_the_boot_makes_the_directories_of_the_sockets_again(self):
        modes = [0o2770, 0o755, 0o755]
        self.assertEqual([path.stat().st_mode & 0o7777 for path in self.directories], modes)
        self.assertEqual(self.rule.stat().st_mode & 0o777, 0o644)
        self.assertEqual([line.split()[2:5] for line in self.rule.read_text().splitlines()[1:]],
                         [["2770", self.config.user_system, self.config.user_system], ["0755", "root", "root"],
                          ["0755", "agents-services", "agents-services"]])
        self.reboot()
        self.assertEqual([path.stat().st_mode & 0o7777 for path in self.directories], modes)
        for suffix, _, _ in RUNTIME_UNITS:  # Each unit finds what it may write to.
            unit = f"agents-system{suffix}.service"
            self.assertEqual(self.runner(["systemctl", "enable", "--now", unit]).returncode, 0, unit)

    def test_reinstall_after_a_boot_needs_neither_a_marker_nor_a_journal_on_the_command_line(self):
        for booted in (False, True, True):
            if booted:
                self.reboot()
            self.assertFalse((self.config.runtime_dir / MARKER_NAME).exists())
            self.assertEqual(self.reinstall()["status"], "reinstalled")

    def test_uninstall_after_a_boot_leaves_nothing_in_run_even_with_a_dead_socket(self):
        self.reboot()
        for directory in self.directories:
            self.leave_socket(directory)
        journal = self.uninstall()["journal"]
        self.assertEqual(list((self.system_root / "run").iterdir()), [])
        self.assertFalse(self.rule.exists())
        InstallationRollback(runner=self.runner, effective_uid=0).rollback(Path(journal))
        self.assertTrue(self.rule.is_file())
        self.assertEqual([path.stat().st_mode & 0o7777 for path in self.directories], [0o2770, 0o755, 0o755])

    def test_install_over_what_a_manual_removal_left(self):
        for path in (self.config.install_dir, self.config.config_dir, self.config.data_dir, self.units, InstallJournal.directory("agents-system")):
            shutil.rmtree(path)
        self.units.mkdir()
        self.leave_socket(self.directories[0])
        self.assertTrue((self.config.commands_dir / "asystem").is_symlink())
        with patch.object(self.installer, "_prepare_account", return_value=(os.getuid(), os.getgid())):
            result = self.installer.install_configuration(self.config)  # without --force
        self.assertEqual(result["status"], "installed")
        self.assertTrue((self.config.commands_dir / "asystem").resolve().is_file())

    def test_install_keeps_the_data_of_an_uninstalled_system(self):
        (self.config.data_dir / "keep.txt").write_text("saved")
        self.uninstall()
        with patch.object(self.installer, "_prepare_account", return_value=(os.getuid(), os.getgid())):
            self.installer.install_configuration(self.config)
        self.assertEqual((self.config.data_dir / "keep.txt").read_text(), "saved")

    def test_a_standing_installation_and_foreign_paths_still_stop_the_installer(self):
        with self.assertRaisesRegex(InstallationError, "Instalacja już istnieje.*reinstall"):
            self.installer.install_configuration(self.config)
        command = self.config.commands_dir / "asystem"
        command.unlink()
        command.symlink_to("/bin/true")
        for force in (False, True):
            with self.assertRaisesRegex(InstallationError, "obcego dowiązania"):
                self.installer.install_configuration(replace(self.config, force=force))
        self.assertEqual(os.readlink(command), "/bin/true")

    def test_a_service_that_does_not_answer_is_named_with_its_log_and_rolled_back(self):
        silent = Path(self.environment_value("SYSTEM_DOCKER_RUNTIME_SOCKET"))
        self.installer.socket_answers = lambda path: path != silent
        with patch("install.src.installer.SERVICE_READY_SECONDS", 0.0), \
                self.assertRaisesRegex(InstallationError, "(?s)agents-system-docker.service.*the last words of the service"):
            self.reinstall()
        self.assertEqual(InstallJournal.open(self.journals[-1].root).state["status"], "rolled-back")
        self.assertTrue((self.config.install_dir / MARKER_NAME).is_file())
        self.installer.socket_answers = lambda path: True
        self.assertEqual(self.reinstall()["status"], "reinstalled")  # the journal rolled back does not count

    def test_every_unit_has_the_socket_that_its_runtime_opens(self):
        for (suffix, _, _), variable in zip(RUNTIME_UNITS, RUNTIME_UNIT_SOCKETS, strict=True):
            path = Path(self.environment_value(variable))
            self.assertIn(path.parent, self.directories)
            self.assertIn({"": "main_app", "-manager": "manager", "-docker": "docker", "-shell": "shell", "-services": "services"}[suffix], str(path))

    def test_purge_also_deletes_the_journals_with_their_copies_of_keys(self):
        self.assertIsNone(self.uninstall("--purge-data")["journal"])
        self.assertFalse(InstallJournal.directory("agents-system").exists())
        self.assertFalse(self.config.data_dir.exists())

    def test_the_payload_has_no_caches_or_downloaded_packages(self):
        self.assertEqual([path for path in self.config.install_dir.rglob("*") if path.name in {"__pycache__", "node_modules"}], [])


class JournalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        state = patch.object(InstallJournal, "state_root", self.base)
        state.start()
        self.addCleanup(state.stop)

    def journal(self, status):
        journal = InstallJournal.create("house", {})
        if status != "running":
            journal.finish(status)
        return journal

    def test_the_latest_journal_is_the_last_operation_that_stands(self):
        with self.assertRaisesRegex(InstallationError, "Brak dziennika instalacji.*install.sh --yes --force"):
            InstallJournal.latest("house")
        standing = self.journal("success")
        self.journal("rolled-back")
        self.assertEqual(InstallJournal.latest("house").root, standing.root)
        for status in ("running", "failed", "rollback-failed"):
            interrupted = self.journal(status)
            with self.assertRaisesRegex(InstallationError, f"przerwana.*rollback.sh --yes --journal {interrupted.root}"):
                InstallJournal.latest("house")
            interrupted.finish("rolled-back")
        self.assertEqual(InstallJournal.latest("house").root, standing.root)

    def test_old_finished_journals_are_deleted_and_an_interrupted_one_stays(self):
        interrupted = self.journal("rollback-failed")
        finished = [self.journal("success") for _ in range(KEPT_JOURNALS + 2)]
        InstallJournal.prune("house")
        self.assertEqual({path.name for path in InstallJournal.directory("house").iterdir()},
                         {interrupted.root.name, *(journal.root.name for journal in finished[2:])})

    def test_only_root_can_read_them_and_a_foreign_directory_is_refused(self):
        journal = self.journal("success")
        directory = InstallJournal.directory("house")
        self.assertEqual([path.stat().st_mode & 0o777 for path in (directory, journal.root, journal.path)], [0o700, 0o700, 0o600])
        directory.chmod(0o770)
        for use in (lambda: InstallJournal.create("house", {}), lambda: InstallJournal.open(journal.root), lambda: InstallJournal.latest("house")):
            with self.assertRaisesRegex(InstallationError, "0700"):
                use()
        directory.chmod(0o700)
        with self.assertRaisesRegex(InstallationError, "Nieprawidłowy katalog dziennika"):
            InstallJournal.open(Path("/tmp") / journal.root.name)

    def test_a_copy_of_a_directory_skips_its_sockets(self):
        source = self.base / "source"
        source.mkdir()
        (source / "kept").write_text("x")
        with closing(socket.socket(socket.AF_UNIX)) as server:
            server.bind(str(source / "socket"))
        os.mkfifo(source / "pipe")
        journal = self.journal("running")
        backup, metadata = journal.backup(source)
        self.assertEqual([path.name for path in (journal.root / backup).iterdir()], ["kept"])
        self.assertEqual({entry["path"] for entry in metadata["tree"]}, {".", "kept"})


class RuntimeDirectoryTests(unittest.TestCase):
    configuration = SimpleNamespace(runtime_dir=Path("/run/house"), user_system="keeper")

    def test_the_settings_cannot_point_root_at_another_directory(self):
        for path in ("/etc", "/run/other", "/run/house/shell", "/run/house"):
            with self.subTest(path=path), self.assertRaisesRegex(InstallationError, "SYSTEM_SHELL_RUNTIME_DIR"):
                runtime_directories(self.configuration, {"SYSTEM_SHELL_RUNTIME_DIR": path})
        with self.assertRaisesRegex(InstallationError, "Niedozwolony znak"):
            rule_text(runtime_directories(self.configuration, {"SYSTEM_SHELL_RUNTIME_DIR": '/run/house-%h'}))

    def test_systemd_accepts_the_rule(self):
        with tempfile.TemporaryDirectory() as temporary:
            configuration = SimpleNamespace(runtime_dir=Path(temporary, "a house"), user_system=str(os.getuid()))
            rule = Path(temporary, "house.conf")
            rule.write_text(rule_text(runtime_directories(configuration, {})).replace(f" {os.getuid()} {os.getuid()} ", " - - "))
            result = subprocess.run(["systemd-tmpfiles", "--create", str(rule)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(configuration.runtime_dir.stat().st_mode & 0o7777, 0o2770)

    def test_a_directory_of_another_account_is_refused(self):
        with self.assertRaisesRegex(InstallationError, "obcego właściciela"):
            validate_runtime_directory(Path("/etc"), "nobody")
        with self.assertRaisesRegex(InstallationError, "Obcy katalog"):
            validate_runtime_directory(Path("/etc/passwd"), "nobody")

    def test_a_socket_file_without_a_listener_does_not_answer(self):
        with tempfile.TemporaryDirectory() as temporary, closing(socket.socket(socket.AF_UNIX)) as server:
            path = Path(temporary, "socket")
            self.assertFalse(answers(path))
            server.bind(str(path))
            self.assertFalse(answers(path))
            server.listen()
            self.assertTrue(answers(path))


if __name__ == "__main__":
    unittest.main()
