"""Personality files as copies, and readable errors of commands run as the gateway user."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager_runtime.app.exceptions import AgentAuthenticationError, AgentModelError
from agents_manager_runtime.app.open_claw import OpenClawFacade
from agents_manager_runtime.app.services import PersonalityService, SystemService

SYSTEM = "agents_manager_runtime.app.services.system_service"


class CopyAgentFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source, self.home = Path(directory.name) / "personality", Path(directory.name) / "home"
        self.source.mkdir()
        self.home.mkdir()
        (self.source / "SOUL.md").write_text("soul")
        (self.source / "notes.txt").write_text("no")
        self.system = SystemService(object())

    def test_old_links_become_regular_read_only_files(self) -> None:
        (self.home / "SOUL.md").symlink_to(self.source / "SOUL.md")
        self.assertEqual(self.system.copy_agent_files(self.source, self.home, "md"), ["SOUL.md"])
        info = (self.home / "SOUL.md").lstat()
        self.assertTrue(stat.S_ISREG(info.st_mode))
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o644)
        self.assertEqual(os.listdir(self.home), ["SOUL.md"])

    def test_a_link_planted_in_the_home_is_not_written_through(self) -> None:
        victim = self.home.parent / "victim"
        victim.write_text("untouched")
        (self.home / "SOUL.md").symlink_to(victim)
        self.system.copy_agent_files(self.source, self.home, "md")
        self.assertEqual(victim.read_text(), "untouched")
        self.assertEqual((self.home / "SOUL.md").read_text(), "soul")

    def test_a_copied_file_does_not_inherit_the_agents_rights_from_the_home(self) -> None:
        """A real ACL: with only the mask in the way, any later chmod g+w would let the agent write."""
        if shutil.which("setfacl") is None or subprocess.run(
                ["setfacl", "-d", "-m", "u:nobody:rwx", str(self.home)], capture_output=True).returncode:
            self.skipTest("no setfacl, or a file system without ACLs")
        (self.home / "own.md").write_text("inherits")
        self.assertIn("system.posix_acl_access", os.listxattr(self.home / "own.md"))
        self.system.copy_agent_files(self.source, self.home, "md")
        self.assertNotIn("system.posix_acl_access", os.listxattr(self.home / "SOUL.md"))
        self.assertEqual(stat.S_IMODE((self.home / "SOUL.md").stat().st_mode), 0o644)

    def test_missing_directories_are_errors(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self.system.copy_agent_files(self.source / "none", self.home, "md")
        with self.assertRaises(FileNotFoundError):
            self.system.copy_agent_files(self.source, self.home / "none", "md")


class ProtectedHomeTests(unittest.TestCase):
    """The agent may write to its home, but must not replace its rules there (AGENTS.md, SOUL.md)."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(os.path.realpath(directory.name)) / "tester"
        self.home.mkdir()
        self.system = SystemService(object())
        self.commands: list[list[str]] = []
        patcher = patch.object(self.system, "_run_command", side_effect=lambda command: self.commands.append(command) or True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_home_goes_to_root_with_the_sticky_bit_and_the_agent_keeps_its_rights(self) -> None:
        self.system.protect_home(self.home, "tester")
        home = str(self.home)
        self.assertEqual(self.commands, [["setfacl", "-m", "u:tester:rwx", "--", home],
                                         ["chown", "--no-dereference", "root", "--", home],
                                         ["chmod", "+t", "--", home]])

    def test_installation_ends_with_the_protection(self) -> None:
        with patch(f"{SYSTEM}.pwd.getpwnam"):
            self.system.set_dir_privs(self.home, "tester", "gateway")
        steps = [command[:2] for command in self.commands]
        self.assertEqual(steps[0], ["chmod", "0750"], "a later chmod would take the sticky bit away")
        self.assertEqual(self.commands[-1][:2], ["chmod", "+t"])

    def test_dangerous_paths_are_refused(self) -> None:
        for path in (Path("/"), Path("relative"), self.home / ".." / "tester", self.home / "missing"):
            with self.subTest(path), self.assertRaises((ValueError, FileNotFoundError)):
                self.system.protect_home(path, "tester")
        self.assertEqual(self.commands, [])

    def test_personality_is_copied_into_an_already_protected_home(self) -> None:
        system, data = MagicMock(), MagicMock()
        data.get_agents_path.return_value = "/data/tester"
        data.get_agent_data.return_value = {"schema_version": 1, "kind": "agent-config", "name": "tester",
                                            "user": "tester", "model": "m"}
        configuration = type("Configuration", (), {"AGENT_PERSONALITY_DIR_NAME": "personality"})()
        PersonalityService(MagicMock(), data, system, configuration).apply_personality("tester")
        self.assertEqual(system.mock_calls, [call.protect_home("/home/tester", "tester"),
                                             call.copy_agent_files(Path("/data/tester/personality"), "/home/tester", "md")])

    def account(self) -> SimpleNamespace:
        return SimpleNamespace(pw_uid=1500, pw_gid=1500, pw_dir=str(self.home))

    def test_protected_home_is_given_back_before_the_account_is_removed(self) -> None:
        info = SimpleNamespace(st_mode=stat.S_IFDIR | 0o1770, st_uid=0, st_gid=1500)
        with patch(f"{SYSTEM}.pwd.getpwnam", return_value=self.account()), patch.object(Path, "lstat", return_value=info):
            self.system.remove_agent_user("tester")
        self.assertEqual(self.commands, [["chown", "--no-dereference", "tester", "--", str(self.home)],
                                         ["userdel", "--remove", "--", "tester"]])

    def test_a_directory_not_marked_by_us_is_left_to_userdel(self) -> None:
        directory = stat.S_IFDIR
        for reason, mode, uid, gid in (("the account's own", directory | 0o1770, 1500, 1500), ("not sticky", directory | 0o770, 0, 1500),
                                       ("like /tmp", directory | 0o1777, 0, 0), ("a link", stat.S_IFLNK | 0o1777, 0, 1500)):
            self.commands.clear()
            info = SimpleNamespace(st_mode=mode, st_uid=uid, st_gid=gid)
            with self.subTest(reason), patch(f"{SYSTEM}.pwd.getpwnam", return_value=self.account()), \
                    patch.object(Path, "lstat", return_value=info):
                self.system.remove_agent_user("tester")
                self.assertEqual(self.commands, [["userdel", "--remove", "--", "tester"]])

    def test_a_missing_home_does_not_stop_the_removal(self) -> None:
        self.home.rmdir()
        with patch(f"{SYSTEM}.pwd.getpwnam", return_value=self.account()):
            self.assertTrue(self.system.remove_agent_user("tester"))
        self.assertEqual(self.commands, [["userdel", "--remove", "--", "tester"]])


class CommandErrorTests(unittest.TestCase):
    """The real bash command line, without the runuser prefix (it needs root)."""

    def setUp(self) -> None:
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        Path(home.name, ".bashrc").write_text("echo startup noise >&2\n")
        Path(home.name, ".hushlogin").touch()  # no sudo hint of the distribution
        Path(home.name, ".bash_profile").write_text(". ~/.bashrc\n")
        self.facade = OpenClawFacade()
        real_command = self.facade._user_command

        def without_runuser(command: list[str]) -> list[str]:
            full = real_command(command)
            self.assertEqual(full[:4], ["runuser", "-u", self.facade.gateway_user(), "--"])
            return ["env", f"HOME={home.name}", *full[4:]]

        patcher = patch.object(self.facade, "_user_command", without_runuser)
        patcher.start()
        self.addCleanup(patcher.stop)

    def failure(self, script: str, **options) -> dict:
        with self.assertLogs("agents_manager_runtime", "ERROR"), self.assertRaises(RuntimeError) as raised:
            self.facade._run_as_user(["sh", "-c", script, "x", "two words"], **options)
        return raised.exception.args[0]

    def test_startup_noise_is_not_part_of_the_error(self) -> None:
        failure = self.failure('echo "real $1" >&2; exit 3')
        self.assertEqual((failure["err"], failure["det"]), ("real two words", "Command failed, error code: 3"))

    def test_arguments_are_never_read_by_the_shell(self) -> None:
        argument = "a b; $(touch injected) `id` 'x' \"y\" *"
        self.assertEqual(self.facade._run_as_user(["printf", "%s", argument]).stdout, argument)

    def test_a_hung_command_is_stopped_with_its_children(self) -> None:
        started = time.monotonic()
        failure = self.failure('sleep 60 & echo $!; wait', timeout=1.5)
        self.assertLess(time.monotonic() - started, 10)
        self.assertIn("did not finish in 1.5 s", failure["det"])
        with self.assertRaises(ProcessLookupError):
            for _ in range(50):  # the orphan is reaped by init, not by us
                os.kill(int(failure["out"]), 0)
                time.sleep(0.1)

    def test_the_output_of_a_command_is_not_logged(self) -> None:
        with self.assertLogs("agents_manager_runtime", "DEBUG") as logs:
            self.assertEqual(self.facade._run_as_user(["echo", "secret answer"]).stdout, "secret answer\n")
        self.assertNotIn("secret answer", "\n".join(logs.output[-1:]).replace("['echo', 'secret answer']", ""))

    def test_missing_login_and_unknown_model_are_named(self) -> None:
        for text, error, advice in (("401 Unauthorized: Missing bearer", AgentAuthenticationError, "asystem agents login -n mimir"),
                                    ("model_not_found: gpt-0", AgentModelError, "mimir")):
            with self.subTest(text), patch.object(OpenClawFacade, "_run_as_user",
                                                  side_effect=RuntimeError({"err": text, "out": "", "det": ""})):
                with self.assertRaises(error) as raised:
                    self.facade.run_agent("mimir", "hi", 0)
                self.assertIn(advice, str(raised.exception))
                self.assertIn(text, str(raised.exception))

    def test_other_failures_stay_as_they_are(self) -> None:
        error = RuntimeError({"err": "gateway unreachable", "out": "", "det": ""})
        with patch.object(OpenClawFacade, "_run_as_user", side_effect=error):
            with self.assertRaises(RuntimeError) as raised:
                self.facade.run_agent("mimir", "hi", 0)
        self.assertIs(raised.exception, error)


if __name__ == "__main__":
    unittest.main()
