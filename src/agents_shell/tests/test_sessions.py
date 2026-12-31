"""Shell sessions: state between commands, its limits, and commands that leave jobs behind."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_shell.app.application import ShellApplication
from agents_shell.app.models import Caller, PolicyDecision, SessionState, ShellRequest
from agents_shell.app.policies import CommandPolicy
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


class SessionBusyTests(SessionCase):
    """One session runs one command at a time; another one is refused at once, not queued."""

    def test_busy_rejects_before_execution_and_releases_after_save(self) -> None:
        entered, release, rejected_started = threading.Event(), threading.Event(), threading.Event()
        original = ExecutionService.run

        def controlled_run(executor, request):
            if request.command == "export AA=1":
                entered.set()
                if not release.wait(10):
                    raise TimeoutError("Test did not release command A")
            elif request.command == "export BB=2":
                rejected_started.set()
            return original(executor, request)

        with patch.object(ExecutionService, "run", controlled_run), ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.shell, "export AA=1")
            try:
                self.assertTrue(entered.wait(3))
                result = pool.submit(self.shell, "export BB=2").result(timeout=3)
                self.assertEqual((result["status"], result["session"]), ("session_busy", {"id": "one"}), result)
                self.assertFalse(rejected_started.is_set())
                third = pool.submit(self.shell, "echo busy").result(timeout=3)
                self.assertEqual(third["status"], "session_busy", "a refusal must not free the session")
                for free in ("two", None):
                    other = pool.submit(self.shell, "echo free", session=free).result(timeout=3)
                    self.assertEqual(other["stdout"], "free\n")
            finally:
                release.set()
            done = first.result(timeout=3)
            self.assertEqual((done["status"], done["session"]["saved"]), ("completed", True), done)

        self.assertEqual(self.output('echo "$AA:$BB"'), "1:\n")
        self.shell("export BB=2")
        self.assertEqual(self.output('echo "$AA:$BB"'), "1:2\n")

    def test_session_is_busy_until_the_state_is_saved(self) -> None:
        saving, release = threading.Event(), threading.Event()
        original = SessionService.save

        def slow_save(store, *arguments):
            saving.set()
            release.wait(10)
            original(store, *arguments)

        with patch.object(SessionService, "save", slow_save), ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.shell, "export AA=1")
            try:
                self.assertTrue(saving.wait(3))
                self.assertEqual(self.shell("export AA=2")["status"], "session_busy")
            finally:
                release.set()
            self.assertEqual(first.result(timeout=3)["status"], "completed")
        self.assertEqual(self.output("echo $AA"), "1\n")

    def test_session_is_free_after_every_way_a_command_ends(self) -> None:
        self.assertEqual(self.shell("sleep 20", timeout=1)["status"], "timeout")
        self.assertEqual(self.output("echo free"), "free\n")
        self.assertFalse(self.shell("exec true")["session"]["saved"])
        self.assertEqual(self.output("echo free"), "free\n")
        with patch.object(ExecutionService, "run", side_effect=OSError("no more processes")):
            self.assertEqual(self.shell("true")["status"], "failed")
        self.assertEqual(self.output("echo free"), "free\n")

    def test_denied_command_frees_the_session(self) -> None:
        class DenyRm(CommandPolicy):
            def check(self, request: ShellRequest) -> PolicyDecision:
                return PolicyDecision.deny("no-rm", "rm") if "rm" in request.command else PolicyDecision.allow("rest")

        self.app = ShellApplication(object(), {}, policy=DenyRm())
        self.assertEqual(self.shell("rm x")["status"], "denied")
        self.assertEqual(self.output("echo free"), "free\n")

    def test_background_job_does_not_keep_the_session_busy(self) -> None:
        job = int(self.output("sleep 15 >/dev/null 2>&1 & echo $!"))
        try:
            self.assertEqual(self.output("echo free"), "free\n")
        finally:
            os.kill(job, 15)


class SessionStoreTests(unittest.TestCase):
    def test_accounts_reserve_the_same_id_separately(self) -> None:
        store = SessionService()
        self.assertTrue(store.reserve(caller(1001), "same"))
        self.assertTrue(store.reserve(caller(1002), "same"))
        self.assertFalse(store.reserve(caller(1001), "same"))
        store.release(caller(1002), "same")
        self.assertFalse(store.reserve(caller(1001), "same"), "released by the other account only")
        store.release(caller(1001), "same")
        self.assertTrue(store.reserve(caller(1001), "same"))

    def test_only_one_of_many_gets_the_reservation(self) -> None:
        store, start = SessionService(), threading.Barrier(16)

        def take(_: int) -> bool:
            start.wait(5)
            return store.reserve(caller(1001), "new")
        with ThreadPoolExecutor(max_workers=16) as pool:
            self.assertEqual(sum(pool.map(take, range(16))), 1)

    def test_reserved_session_outlives_the_limits(self) -> None:
        store = SessionService()
        store.save(caller(1001), "used", SessionState("/used"))
        store.reserve(caller(1001), "used")
        for number in range(store.MAX_PER_USER + 1):
            store.save(caller(1001), f"s{number}", SessionState("/"))
        store.IDLE_SECONDS = -1
        self.assertEqual(store.get(caller(1001), "used"), SessionState("/used"))
        store.release(caller(1001), "used")
        self.assertIsNone(store.get(caller(1001), "used"), "free again, so it may end")

    def test_limit_waits_when_every_session_is_reserved(self) -> None:
        store = SessionService()
        names = [f"s{number}" for number in range(store.MAX_PER_USER + 1)]
        for name in names:
            store.reserve(caller(1001), name)
            store.save(caller(1001), name, SessionState("/"))
        for name in names:
            self.assertIsNotNone(store.get(caller(1001), name), name)
            store.release(caller(1001), name)
        store.save(caller(1001), "next", SessionState("/"))
        kept = [name for name in names if store.get(caller(1001), name)]
        self.assertEqual(kept, names[2:], "back to the limit: the least recently used ones went")

    def test_reading_the_state_counts_as_use(self) -> None:
        store = SessionService()
        for number in range(store.MAX_PER_USER):
            store.save(caller(1001), f"s{number}", SessionState("/"))
        store.get(caller(1001), "s0")
        store.save(caller(1001), "next", SessionState("/"))
        self.assertIsNotNone(store.get(caller(1001), "s0"))
        self.assertIsNone(store.get(caller(1001), "s1"))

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
