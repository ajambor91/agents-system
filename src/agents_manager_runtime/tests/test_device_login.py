"""A device-code login on a real pseudo-terminal, with a shell script in place of OpenClaw."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager_runtime.app.open_claw.device_login import DeviceLogin

CODE = "printf 'URL: https://auth.example/device \\nCode: ABCD-12345 \\nThe code expires in 10 minutes\\n'; "
SAVED = "printf 'Auth profile: openai:mimir (openai/oauth)\\n'; "


class DeviceLoginCase(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.confirmed = Path(temporary.name) / "confirmed"
        self.child = Path(temporary.name) / "child"
        for name, value in (("POLL_SECONDS", 0.05), ("STOP_GRACE_SECONDS", 1)):
            self.set(name, value)

    def set(self, name: str, value: float) -> None:
        patcher = patch.object(DeviceLogin, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def login(self, script: str, **options) -> DeviceLogin:
        script = script.replace("WAIT", f"while [ ! -e '{self.confirmed}' ]; do sleep 0.05; done")
        login = DeviceLogin(["sh", "-c", f"echo started; {script}"], "openai:mimir", "started", **options)
        self.addCleanup(login.cancel)
        return login

    def finish(self, login: DeviceLogin, seconds: float = 8) -> str:
        login._reader.join(seconds)
        self.assertFalse(login._reader.is_alive(), "the login did not finish")
        return login.state

    def assertGone(self, pid: int) -> None:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.05)
        self.fail(f"process {pid} is still running")


class DeviceLoginTests(DeviceLoginCase):
    def test_the_code_is_reported_and_the_command_waits_for_its_confirmation(self) -> None:
        login = self.login(CODE + "WAIT; " + SAVED)
        self.assertTrue(login.wait_for_code(5))
        self.assertEqual((login.state, login.verification_url, login.user_code),
                         ("waiting", "https://auth.example/device", "ABCD-12345"))
        self.assertAlmostEqual(login.expires_at, time.time() + 600, delta=10)
        self.confirmed.touch()
        self.assertEqual(self.finish(login), "completed")
        self.assertIsNone(login.reason)

    def test_a_code_that_arrives_in_pieces_is_never_cut(self) -> None:
        login = self.login("printf 'URL: https://auth.example/device \\nCo'; sleep 0.1; printf 'de: \\033['; sleep 0.1; "
                           "printf '1mABCD-1'; sleep 0.3; printf '2345\\033[0m\\n'; WAIT")
        self.assertTrue(login.wait_for_code(5))
        self.assertEqual(login.user_code, "ABCD-12345")

    def test_a_failure_before_the_code_ends_the_waiting_at_once(self) -> None:
        started = time.monotonic()
        login = self.login("printf '│ provider is down\\n'; exit 1")
        self.assertFalse(login.wait_for_code(30))
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual((self.finish(login), login.reason), ("failed", "provider is down"))

    def test_a_known_failure_is_explained_in_our_words(self) -> None:
        login = self.login("echo banner; echo 'Error: Unknown auth method x'; exit 1", known_failures={"Unknown auth method": "nie da się"})
        self.assertEqual((self.finish(login), login.reason), ("failed", "nie da się"))

    def test_an_unconfirmed_code_expires_and_the_command_is_stopped(self) -> None:
        self.set("LIFETIME_SECONDS", 0.6)
        login = self.login(CODE + "WAIT")
        self.assertEqual(self.finish(login), "failed")
        self.assertIn("wygasł", login.reason)
        self.assertGone(login._process.pid)

    def test_cancelling_stops_the_command_and_its_children(self) -> None:
        login = self.login(f"sleep 60 & echo $! > '{self.child}'; {CODE} wait")
        self.assertTrue(login.wait_for_code(5))
        login.cancel()
        self.assertEqual(login.state, "cancelled")
        self.assertGone(login._process.pid)
        self.assertGone(int(self.child.read_text()))
        login.cancel()
        self.assertEqual(login.state, "cancelled")

    def test_a_command_that_ignores_the_polite_signal_is_killed(self) -> None:
        self.set("STOP_GRACE_SECONDS", 0.3)
        login = self.login("trap '' TERM; " + CODE + "WAIT")
        self.assertTrue(login.wait_for_code(5))
        login.cancel()
        self.finish(login)
        self.assertGone(login._process.pid)

    def test_a_saved_login_counts_also_when_the_command_then_hangs(self) -> None:
        self.set("EXIT_GRACE_SECONDS", 0.3)
        login = self.login(CODE + SAVED + "printf 'Update model access? '; sleep 60")
        self.assertEqual(self.finish(login), "completed")
        self.assertGone(login._process.pid)

    def test_cancelling_right_after_the_confirmation_keeps_the_login(self) -> None:
        login = self.login(CODE + SAVED + "sleep 60")
        self.assertTrue(login.wait_for_code(5))
        time.sleep(0.3)
        login.cancel()
        self.assertEqual(self.finish(login), "completed")

    def test_the_login_of_another_profile_is_not_taken_for_ours(self) -> None:
        login = self.login("echo 'Auth profile: openai:mimir2 (openai/oauth)'; exit 1")
        self.assertEqual(self.finish(login), "failed")

    def test_neither_the_code_nor_the_output_is_logged(self) -> None:
        with self.assertLogs("agents_manager_runtime", "DEBUG") as logs:
            login = self.login(CODE + "exit 1")
            self.finish(login)
        self.assertNotIn("ABCD-12345", "\n".join(logs.output))


if __name__ == "__main__":
    unittest.main()
