"""agents_shell application: validation, policy hook, caller identity and real bash execution."""
from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_shell.app.application import ShellApplication
from agents_shell.app.models import PolicyDecision, ShellRequest
from agents_shell.app.policies import CommandPolicy
from agents_shell.app.services import CallerService, ExecutionService
from manifests import ManifestValidator

MANIFEST = json.loads((SRC / "agents_shell/resources/agents_shell.module.json").read_text())
ME = pwd.getpwuid(os.getuid())


class DenyPolicy(CommandPolicy):
    def __init__(self) -> None:
        self.seen: list[ShellRequest] = []

    def check(self, request: ShellRequest) -> PolicyDecision:
        self.seen.append(request)
        return PolicyDecision.deny("no-rm", "rm is not allowed")


class BrokenPolicy(CommandPolicy):
    def check(self, request: ShellRequest) -> PolicyDecision:
        raise RuntimeError("policy file missing")


def self_context() -> dict:
    return {"peer": {"pid": os.getpid(), "uid": os.getuid(), "gid": os.getgid()}}


class ShellApplicationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = ShellApplication(object(), MANIFEST)

    def run_command(self, app: ShellApplication | None = None, runtime=None, **flags) -> dict:
        return (app or self.app).execute("shell_exec", flags, "agents_shell", _runtime=runtime)

    def test_manifest_is_valid(self) -> None:
        self.assertTrue(ManifestValidator.validate(MANIFEST))

    def test_runs_bash_and_returns_output_and_exit_code(self) -> None:
        result = self.run_command(command="echo out; echo err >&2; exit 3")
        self.assertEqual(result["status"], "completed")
        self.assertEqual((result["stdout"], result["stderr"], result["returncode"]), ("out\n", "err\n", 3))
        self.assertEqual(result["user"], ME.pw_name)
        self.assertEqual(result["decision"], {"allowed": True, "rule": "allow-all", "reason": None})

    def test_runs_in_home_by_default_and_in_cwd_when_given(self) -> None:
        self.assertEqual(self.run_command(command="pwd")["stdout"].strip(), os.path.realpath(ME.pw_dir))
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_command(command="pwd", cwd=directory)
        self.assertEqual(result["stdout"].strip(), os.path.realpath(directory))

    def test_missing_cwd_fails_inside_the_child(self) -> None:
        result = self.run_command(command="pwd", cwd="/nonexistent/agents-shell")
        self.assertEqual(result["status"], "completed")
        self.assertNotEqual(result["returncode"], 0)
        self.assertIn("/nonexistent/agents-shell", result["stderr"])

    def test_environment_is_minimal_and_profiles_are_not_read(self) -> None:
        os.environ["AGENTS_SHELL_TEST_SECRET"] = "leak"
        self.addCleanup(os.environ.pop, "AGENTS_SHELL_TEST_SECRET", None)
        result = self.run_command(command='echo "[$AGENTS_SHELL_TEST_SECRET] $HOME $USER $AGENTS_SHELL"; umask')
        self.assertEqual(result["stdout"].splitlines(), [f"[] {ME.pw_dir} {ME.pw_name} 1", "0077"])

    def test_command_cannot_gain_privileges(self) -> None:
        result = self.run_command(command="grep NoNewPrivs /proc/self/status")
        self.assertEqual(result["stdout"].split(), ["NoNewPrivs:", "1"])

    def test_timeout_kills_the_process_group(self) -> None:
        result = self.run_command(command="sleep 30 & sleep 30", timeout=1)
        self.assertEqual(result["status"], "timeout")
        self.assertTrue(result["timed_out"])
        self.assertLess(result["duration_ms"], 10_000)

    def test_output_is_truncated_to_the_limit(self) -> None:
        limit = ExecutionService.OUTPUT_LIMIT_BYTES
        result = self.run_command(command=f"head -c {limit + 1000} /dev/zero | tr '\\0' x")
        self.assertEqual(len(result["stdout"]), limit)
        self.assertTrue(result["stdout_truncated"])
        self.assertFalse(result["stderr_truncated"])

    def test_invalid_flags_are_reported_as_failures(self) -> None:
        cases = [
            {},
            {"command": "   "},
            {"command": "a\x00b"},
            {"command": "x" * (64 * 1024 + 1)},
            {"command": "true", "cwd": "relative"},
            {"command": "true", "timeout": 0},
            {"command": "true", "timeout": 3601},
            {"command": "true", "timeout": True},
        ]
        for flags in cases:
            with self.subTest(flags={k: str(v)[:20] for k, v in flags.items()}):
                result = self.run_command(**flags)
                self.assertEqual((result["status"], result["error"]), ("failed", "ValueError"))

    def test_unknown_command_fails(self) -> None:
        result = self.app.execute("missing", {}, "agents_shell")
        self.assertEqual((result["status"], result["error"]), ("failed", "LookupError"))

    def test_policy_denial_does_not_run_the_command(self) -> None:
        policy = DenyPolicy()
        app = ShellApplication(object(), MANIFEST, policy=policy)
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "ran"
            result = self.run_command(app, command=f"touch {marker}")
            self.assertFalse(marker.exists())
        self.assertEqual(result["status"], "denied")
        self.assertEqual(result["decision"], {"allowed": False, "rule": "no-rm", "reason": "rm is not allowed"})
        self.assertEqual(policy.seen[0].caller.user, ME.pw_name)
        self.assertEqual(policy.seen[0].timeout_seconds, 300)

    def test_policy_error_fails_closed(self) -> None:
        app = ShellApplication(object(), MANIFEST, policy=BrokenPolicy())
        result = self.run_command(app, command="true")
        self.assertEqual(result["status"], "denied")
        self.assertEqual(result["decision"]["rule"], "policy-error")

    def test_runtime_caller_is_used(self) -> None:
        result = self.run_command(runtime=self_context(), command="id -u")
        self.assertEqual(result["stdout"].strip(), str(os.getuid()))

    def test_runtime_without_peer_credentials_is_refused(self) -> None:
        result = self.run_command(runtime={"peer": None}, command="true")
        self.assertEqual((result["status"], result["error"]), ("failed", "PermissionError"))

    @unittest.skipIf(os.geteuid() == 0, "a non-root process cannot switch users")
    def test_other_user_without_root_is_refused(self) -> None:
        other = next(account for account in pwd.getpwall() if account.pw_uid != os.getuid())
        result = self.run_command(runtime={"peer": {"pid": 1, "uid": other.pw_uid, "gid": other.pw_gid}}, command="id")
        self.assertEqual((result["status"], result["error"]), ("failed", "PermissionError"))

    def test_help_returns_manifest_and_command(self) -> None:
        self.assertEqual(self.app.help(None)["module_name"], "agents_shell")
        self.assertEqual(self.app.help("shell_exec")["command"]["name"], "shell_exec")
        self.assertEqual(self.app.help("missing"), {"message": "Method not found"})


class CallerServiceTests(unittest.TestCase):
    def test_local_caller_is_this_process(self) -> None:
        caller = CallerService().resolve(None)
        self.assertEqual((caller.uid, caller.user, caller.via_runtime), (os.getuid(), ME.pw_name, False))
        self.assertIn(ME.pw_gid, caller.groups)

    def test_unknown_uid_is_refused(self) -> None:
        with self.assertRaises(PermissionError):
            CallerService().resolve({"peer": {"pid": 1, "uid": 2_000_000_000, "gid": 0}})


if __name__ == "__main__":
    unittest.main()
