"""agents-shell client: argv like sh, exit statuses, and a real round trip through the runtime."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Iterator
from contextlib import contextmanager

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_shell.app.application import ShellApplication
from agents_shell.app.models import PolicyDecision, ShellRequest
from agents_shell.app.policies import CommandPolicy
from agents_shell.client.agents_shell import Invocation, ShellError, SOCKET_PATH
from agents_shell.runtime.runtime import Runtime
from agents_shell.tests.test_runtime import configuration_for

CLIENT = SRC / "agents_shell/client/agents_shell.py"
MANIFEST = json.loads((SRC / "agents_shell/resources/agents_shell.module.json").read_text())


class DenyAll(CommandPolicy):
    def check(self, request: ShellRequest) -> PolicyDecision:
        return PolicyDecision.deny("deny-all", "nothing is allowed")


class InvocationTests(unittest.TestCase):
    def test_command_with_ignored_login_and_interactive_flags(self) -> None:
        for argv in (["-c", "id"], ["-lc", "id"], ["-l", "-c", "id"], ["--login", "-ic", "id"], ["--noprofile", "--norc", "-c", "id"]):
            with self.subTest(argv=argv):
                self.assertEqual(Invocation.parse(argv).command_string(), "id")

    def test_positional_arguments_and_set_options(self) -> None:
        invocation = Invocation.parse(["-ec", 'echo "$1 $2"', "name", "a b", "c"])
        self.assertEqual(invocation.command_string(), "set -e\nset -- 'a b' c\necho \"$1 $2\"")

    def test_script_runs_with_bash(self) -> None:
        self.assertEqual(Invocation.parse(["run.sh", "x y"]).command_string(), "/bin/bash -- run.sh 'x y'")

    def test_no_command_means_interactive(self) -> None:
        for argv in ([], ["-l"], ["-i"], ["-s"]):
            with self.subTest(argv=argv):
                self.assertIsNone(Invocation.parse(argv).command_string())

    def test_bad_usage(self) -> None:
        for argv in (["-c"], ["-o", "pipefail", "-c", "id"], ["--rcfile", "x"]):
            with self.subTest(argv=argv), self.assertRaises(ShellError) as raised:
                Invocation.parse(argv)
            self.assertEqual(raised.exception.status, 2)

    def test_socket_path_is_a_render_placeholder(self) -> None:
        self.assertEqual(SOCKET_PATH, "{{SYSTEM_SHELL_RUNTIME_SOCKET}}")


class ClientRoundTripTests(unittest.TestCase):
    policy: CommandPolicy | None = None

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.socket_path = Path(self.tmp.name) / "run" / "shell.sock"
        configuration = configuration_for(self.socket_path)
        runtime = Runtime(configuration, ShellApplication(configuration, MANIFEST, policy=self.policy))
        thread = threading.Thread(target=runtime.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 5
        while not self.socket_path.exists():
            self.assertLess(time.monotonic(), deadline, "runtime socket did not appear")
            time.sleep(0.02)

        def stop() -> None:
            runtime.stop()
            thread.join(5)
        self.addCleanup(stop)

    def shell(self, *argv: str, argv0: str | None = None, stdin: str = "", cwd: str | None = None,
              socket_path: Path | None = None, **environment: str) -> subprocess.CompletedProcess:
        env = {"PATH": os.defpath, "AGENTS_SHELL_SOCKET": str(socket_path or self.socket_path), **environment}
        command = [sys.executable, "-I", str(CLIENT), *argv]
        return subprocess.run(command, input=stdin, capture_output=True, text=True, env=env, cwd=cwd, timeout=60)

    @contextmanager
    def occupied(self, session: str) -> Iterator[None]:
        """A command of another process holds the session until the end of the block."""
        started, release = Path(self.tmp.name) / "started", Path(self.tmp.name) / "release"
        holder = threading.Thread(target=self.shell, args=(
            "-c", f"touch {started}; while [ ! -e {release} ]; do sleep 0.02; done; export HELD=1"),
            kwargs={"AGENTS_SHELL_SESSION": session, "AGENTS_SHELL_TIMEOUT": "20"})
        holder.start()
        try:
            deadline = time.monotonic() + 10
            while not started.exists():
                self.assertLess(time.monotonic(), deadline, "the holding command did not start")
                time.sleep(0.02)
            yield
        finally:
            release.touch()
            holder.join(20)

    def test_busy_session_exits_75_and_runs_nothing(self) -> None:
        ran = Path(self.tmp.name) / "ran"
        with self.occupied("work"):
            busy = self.shell("-c", f"touch {ran}", AGENTS_SHELL_SESSION="work")
            self.assertEqual((busy.returncode, busy.stdout), (75, ""))
            self.assertIn("session_busy", busy.stderr)
            self.assertEqual(self.shell("-c", "echo free", AGENTS_SHELL_SESSION="other").stdout, "free\n")
        self.assertFalse(ran.exists())
        self.assertEqual(self.shell("-c", "echo $HELD", AGENTS_SHELL_SESSION="work").stdout, "1\n")

    def test_command_output_and_exit_status(self) -> None:
        result = self.shell("-c", "echo out; echo err >&2; exit 3")
        self.assertEqual((result.stdout, result.stderr, result.returncode), ("out\n", "err\n", 3))

    def test_login_flags_and_positional_arguments(self) -> None:
        result = self.shell("-lc", 'echo "$1|$2"', "name", "a b", "c")
        self.assertEqual((result.stdout, result.returncode), ("a b|c\n", 0))

    def test_runs_in_the_client_working_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = self.shell("-c", "pwd", cwd=directory)
        self.assertEqual(result.stdout.strip(), os.path.realpath(directory))

    def test_timeout_exits_124(self) -> None:
        result = self.shell("-c", "sleep 30", AGENTS_SHELL_TIMEOUT="1")
        self.assertEqual(result.returncode, 124)
        self.assertIn("timed out", result.stderr)

    def test_interactive_loop_keeps_cd_and_returns_the_last_status(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = self.shell(stdin=f"echo one\ncd {directory}\npwd\nfalse\n")
            self.assertEqual(result.stdout.splitlines(), ["one", os.path.realpath(directory)])
        self.assertEqual(result.returncode, 1)

    def test_interactive_loop_keeps_exported_variables(self) -> None:
        result = self.shell(stdin='export FOO="a b"\ncd /tmp && true\necho "$FOO $PWD"\n')
        self.assertEqual((result.stdout, result.stderr), ("a b /tmp\n", ""))

    def test_loops_do_not_share_a_session(self) -> None:
        self.shell(stdin="export FOO=bar\n")
        self.assertEqual(self.shell(stdin='echo "[$FOO]"\n').stdout, "[]\n")

    def test_named_session_joins_separate_commands(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            real = os.path.realpath(directory)
            self.shell("-c", "export FOO=bar", AGENTS_SHELL_SESSION="work", AGENTS_SHELL_CWD=directory)
            result = self.shell("-c", 'echo "$FOO $PWD"', AGENTS_SHELL_SESSION="work", cwd="/")
            self.assertEqual(result.stdout, f"bar {real}\n")
        self.assertEqual(self.shell("-c", 'echo "[$FOO]"').stdout, "[]\n")

    def test_interactive_exit(self) -> None:
        result = self.shell("-l", stdin="exit 7\necho never\n")
        self.assertEqual((result.stdout, result.returncode), ("", 7))

    def test_missing_runtime_exits_1_with_a_message(self) -> None:
        result = self.shell("-c", "true", socket_path=Path(self.tmp.name) / "missing.sock")
        self.assertEqual(result.returncode, 1)
        self.assertIn("shell runtime is not running", result.stderr)

    def test_invalid_timeout_is_a_usage_error(self) -> None:
        self.assertEqual(self.shell("-c", "true", AGENTS_SHELL_TIMEOUT="0").returncode, 2)


class DeniedRoundTripTests(ClientRoundTripTests):
    policy = DenyAll()

    def test_command_output_and_exit_status(self) -> None:
        result = self.shell("-c", "echo out")
        self.assertEqual((result.stdout, result.returncode), ("", 126))
        self.assertIn("deny-all", result.stderr)

    test_busy_session_exits_75_and_runs_nothing = None
    test_login_flags_and_positional_arguments = None
    test_runs_in_the_client_working_directory = None
    test_timeout_exits_124 = None
    test_interactive_loop_keeps_cd_and_returns_the_last_status = None
    test_interactive_loop_keeps_exported_variables = None
    test_loops_do_not_share_a_session = None
    test_named_session_joins_separate_commands = None
    test_interactive_exit = None


if __name__ == "__main__":
    unittest.main()
