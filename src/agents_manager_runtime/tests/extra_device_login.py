"""Less important device-code login cases: odd output and leftovers."""
from __future__ import annotations

import os
import time
import unittest

from agents_manager_runtime.app.open_claw.device_login import DeviceLogin
from agents_manager_runtime.tests import test_device_login as device


class OddOutputTests(device.DeviceLoginCase):
    def test_success_without_a_code_is_a_login(self) -> None:
        login = self.login(device.SAVED)
        self.assertFalse(login.wait_for_code(5))
        self.assertEqual(self.finish(login), "completed")

    def test_a_code_without_a_validity_is_valid_for_a_quarter(self) -> None:
        login = self.login("printf 'URL: <https://auth.example/device> \\nCode: ABCD1234 \\n'; WAIT")
        self.assertTrue(login.wait_for_code(5))
        self.assertEqual((login.verification_url, login.user_code), ("https://auth.example/device", "ABCD1234"))
        self.assertAlmostEqual(login.expires_at, time.time() + 900, delta=10)

    def test_a_flood_of_output_and_broken_text_do_not_hide_the_code(self) -> None:
        login = self.login("i=0; while [ $i -lt 3000 ]; do printf '\\033[2K\\rwaiting \\377 '; i=$((i+1)); done; " + device.CODE + "WAIT")
        self.assertTrue(login.wait_for_code(10))
        self.assertLessEqual(len(login._text), DeviceLogin.KEPT_CHARACTERS)

    def test_a_failure_without_a_word_reports_the_exit_code(self) -> None:
        login = self.login("exit 7")
        self.assertEqual((self.finish(login), login.reason), ("failed", "openclaw zakończył się kodem 7"))

    def test_a_long_failure_is_cut_to_its_last_lines(self) -> None:
        login = self.login("for i in 1 2 3 4 5 6 7 8 9; do echo line $i; done; exit 1")
        self.finish(login)
        self.assertEqual(login.reason.splitlines(), [f"line {number}" for number in range(4, 10)])

    def test_a_child_that_keeps_the_terminal_open_does_not_delay_the_result(self) -> None:
        login = self.login(f"sleep 5 & echo $! > '{self.child}'; exit 3")
        started = time.monotonic()
        self.assertEqual(self.finish(login), "failed")
        self.assertLess(time.monotonic() - started, 4)

    def test_waiting_has_a_limit_and_does_not_end_the_login(self) -> None:
        login = self.login("WAIT; exit 1")
        self.assertFalse(login.wait_for_code(0.2))
        self.assertEqual(login.state, "waiting")

    def test_a_missing_program_is_an_error_and_leaves_no_open_terminal(self) -> None:
        before = len(os.listdir("/proc/self/fd"))
        with self.assertRaises(FileNotFoundError):
            DeviceLogin(["/nonexistent/openclaw"], "openai:mimir", "started")
        self.assertEqual(len(os.listdir("/proc/self/fd")), before)


if __name__ == "__main__":
    unittest.main()
