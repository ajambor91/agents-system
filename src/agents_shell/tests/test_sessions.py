"""Shell sessions: state between commands, its limits, and commands that leave jobs behind."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_shell.app.application import ShellApplication
from agents_shell.app.models import Caller, SessionState
from agents_shell.app.services import ExecutionService, SessionService


def caller(uid: int) -> Caller:
    return Caller(pid=1, uid=uid, gid=uid, user=f"u{uid}", home="/", groups=(uid,), via_runtime=True)


class SessionCase(unittest.TestCase):
    def setUp(self) -> None:
        self.app = ShellApplication(object(), {})
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = os.path.realpath(directory.name)

    def shell(self, command: str, session: str | None = "one", **flags) -> dict:
        context = {"peer": {"pid": os.getpid(), "uid": os.getuid(), "gid": os.getgid()}}
        if session is not None:
            flags["session"] = session
        return self.app.execute("shell_exec", {"command": command, **flags}, "agents_shell", _runtime=context)

    def output(self, command: str, **flags) -> str:
        result = self.shell(command, **flags)
        self.assertEqual((result.get("status"), result.get("stderr")), ("completed", ""), result)
        return result["stdout"]


class SessionStateTests(SessionCase):
    def test_directory_and_exported_variables_are_kept(self) -> None:
        self.shell(f"cd {self.directory}; export FOO=bar; plain=1")
        self.assertEqual(self.output('echo "$PWD|$FOO|$plain"'), f"{self.directory}|bar|\n")

    def test_first_command_starts_in_home_and_reports_the_session(self) -> None:
        result = self.shell(f"cd {self.directory}")
        self.assertEqual(result["cwd"], os.path.expanduser("~"))
        self.assertEqual(result["session"], {"id": "one", "cwd": self.directory, "saved": True})

    def test_values_survive_quoting(self) -> None:
        value = "a 'b' \"c\" $HOME `id` \\ żółć\nsecond line"
        self.shell("export TRICKY=" + "'" + value.replace("'", "'\\''") + "'")
        self.assertEqual(self.output('printf %s "$TRICKY"'), value)

    def test_exit_status_and_errors_are_those_of_the_command(self) -> None:
        self.assertEqual(self.shell("exit 7")["returncode"], 7)
        self.assertEqual(self.shell("false")["returncode"], 1)
        self.assertEqual(self.shell("set -e; false; echo no")["stdout"], "")
        missing = self.shell("no-such-command")
        self.assertEqual(missing["returncode"], 127)
        # The rest of the message depends on the locale.
        self.assertRegex(missing["stderr"], r"^bash: \w+ 1: no-such-command: ")
        self.assertNotEqual(self.shell("if")["returncode"], 0)

    def test_state_is_saved_when_the_command_exits_with_an_error(self) -> None:
        self.shell(f"cd {self.directory}; exit 3")
        self.assertEqual(self.output("pwd"), f"{self.directory}\n")

    def test_command_sees_no_arguments_of_the_wrapper(self) -> None:
        self.assertEqual(self.output('echo "$#|$0"'), "0|bash\n")

    def test_multiline_commands_and_heredocs(self) -> None:
        self.assertEqual(self.output("for i in 1 2; do\n  cat <<X\nv$i\nX\ndone"), "v1\nv2\n")

    def test_explicit_cwd_moves_the_session(self) -> None:
        self.assertEqual(self.output("pwd", cwd=self.directory), f"{self.directory}\n")
        self.assertEqual(self.output("pwd"), f"{self.directory}\n")

    def test_missing_explicit_cwd_fails_and_keeps_the_session(self) -> None:
        self.shell(f"cd {self.directory}")
        self.assertEqual(self.shell("pwd", cwd="/no/such/dir")["returncode"], 125)
        self.assertEqual(self.output("pwd"), f"{self.directory}\n")

    def test_deleted_directory_falls_back_to_home_with_a_message(self) -> None:
        self.shell(f"mkdir {self.directory}/gone; cd {self.directory}/gone")
        os.rmdir(f"{self.directory}/gone")
        result = self.shell("pwd")
        self.assertEqual(result["stdout"], os.path.expanduser("~") + "\n")
        self.assertIn("session directory is gone", result["stderr"])

    def test_sessions_are_separate_and_optional(self) -> None:
        self.shell(f"cd {self.directory}; export FOO=bar")
        self.assertEqual(self.output('echo "[$FOO]"', session="two"), "[]\n")
        stateless = self.shell('echo "[$FOO]"', session=None)
        self.assertEqual(stateless["stdout"], "[]\n")
        self.assertNotIn("session", stateless)

    def test_timeout_keeps_what_the_command_did_before(self) -> None:
        timed_out = self.shell(f"cd {self.directory}; sleep 20", timeout=1)
        self.assertEqual(timed_out["status"], "timeout")
        self.assertEqual(self.output("pwd"), f"{self.directory}\n")

    def test_replaced_shell_leaves_the_previous_state(self) -> None:
        self.shell(f"cd {self.directory}")
        for command in ("cd /; exec true", "trap : EXIT; cd /", "cd /; kill -KILL $$"):
            self.assertFalse(self.shell(command)["session"]["saved"], command)
        self.assertEqual(self.output("pwd"), f"{self.directory}\n")

    def test_state_over_the_limit_is_not_saved(self) -> None:
        self.shell(f"cd {self.directory}")
        huge = "export A=$(head -c 100000 /dev/zero | tr '\\0' a) B=$(head -c 100000 /dev/zero | tr '\\0' b) " \
               "C=$(head -c 100000 /dev/zero | tr '\\0' c); cd /"
        self.assertFalse(self.shell(huge)["session"]["saved"])
        self.assertEqual(self.output("pwd"), f"{self.directory}\n")

    def test_identity_startup_files_and_functions_are_not_kept(self) -> None:
        self.shell("export HOME=/tmp USER=root BASH_ENV=/tmp/x ENV=/tmp/x; ls() { echo fake; }; export -f ls")
        home = os.path.expanduser("~")
        self.assertEqual(self.output('echo "$HOME|$BASH_ENV|$ENV|$(type -t ls)"'), f"{home}|||file\n")

    def test_no_new_privs_holds_with_a_kept_preload(self) -> None:
        self.shell("export LD_PRELOAD=/no/such/lib.so")
        result = self.shell("grep NoNewPrivs /proc/$$/status")
        self.assertIn("NoNewPrivs:\t1", result["stdout"])
        # setpriv, env and bash start without it; only the caller's own programs try to load it.
        self.assertNotIn("setpriv", result["stderr"])

    def test_invalid_ids_and_a_missing_runtime_are_refused(self) -> None:
        for bad in ("a b", "../x", "x" * 65, "-x"):
            self.assertEqual(self.shell("true", session=bad)["error"], "ValueError", bad)
        local = self.app.execute("shell_exec", {"command": "true", "session": "one"}, "agents_shell")
        self.assertIn("needs the shell runtime", local["details"])


class SessionStoreTests(unittest.TestCase):
    def test_accounts_never_share_a_session(self) -> None:
        store = SessionService()
        store.save(caller(1001), "same", SessionState("/a"))
        self.assertIsNone(store.get(caller(1002), "same"))
        self.assertEqual(store.get(caller(1001), "same"), SessionState("/a"))

    def test_oldest_session_of_the_account_goes_first(self) -> None:
        store = SessionService()
        store.save(caller(1002), "other", SessionState("/"))
        for number in range(store.MAX_PER_USER + 1):
            store.save(caller(1001), f"s{number}", SessionState("/"))
        self.assertIsNone(store.get(caller(1001), "s0"))
        self.assertIsNotNone(store.get(caller(1001), "s1"))
        self.assertIsNotNone(store.get(caller(1002), "other"))

    def test_idle_session_ends(self) -> None:
        store = SessionService()
        store.IDLE_SECONDS = -1
        store.save(caller(1001), "old", SessionState("/"))
        self.assertIsNone(store.get(caller(1001), "old"))


class BackgroundJobTests(SessionCase):
    def test_background_job_does_not_hold_the_answer(self) -> None:
        for session in (None, "one"):
            with self.subTest(session=session):
                started = time.monotonic()
                result = self.shell("sleep 15 & echo $!", session=session)
                self.assertLess(time.monotonic() - started, 5)
                self.assertEqual(result["status"], "completed")
                os.kill(int(result["stdout"]), 15)

    def test_chatty_background_job_does_not_hold_the_answer(self) -> None:
        started = time.monotonic()
        result = self.shell("yes & echo $!; sleep 0.1", session=None)
        self.assertLess(time.monotonic() - started, 8)
        self.assertEqual(result["status"], "completed")

    def test_all_output_written_before_the_exit_is_read(self) -> None:
        size = ExecutionService.OUTPUT_LIMIT_BYTES - 1
        result = self.shell(f"head -c {size} /dev/zero | tr '\\0' x", session=None)
        self.assertEqual((len(result["stdout"]), result["stdout_truncated"]), (size, False))


if __name__ == "__main__":
    unittest.main()
