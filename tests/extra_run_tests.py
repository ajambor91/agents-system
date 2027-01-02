"""The test runner itself: levels, failures, and files that test nothing."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CASE = "import unittest\n{extra}class T(unittest.TestCase):\n"


class RunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "internal_scripts").mkdir()
        shutil.copy2(ROOT / "internal_scripts/run_tests.py", self.root / "internal_scripts")
        self.add("tests/test_first.py", "    def test_a(self): pass\n")
        self.add("src/module/tests/extra_second.py", "    def test_b(self): pass\n    def test_c(self): pass\n")

    def add(self, name: str, body: str, extra: str = "") -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(CASE.format(extra=extra) + body)

    def run_tests(self, *arguments: str, on_github: bool = False) -> tuple[int, str]:
        environment = {name: value for name, value in os.environ.items() if name != "GITHUB_ACTIONS"}
        result = subprocess.run([sys.executable, str(self.root / "internal_scripts/run_tests.py"), *arguments],
                                env={**environment, **({"GITHUB_ACTIONS": "true"} if on_github else {})},
                                capture_output=True, text=True, timeout=60)
        return result.returncode, result.stdout + result.stderr

    def test_levels_are_told_apart_by_the_file_name(self) -> None:
        for arguments, summary in (((), "1 files, 1 tests, 0"), (("--level", "2"), "1 files, 2 tests, 0"),
                                   (("--level", "all"), "2 files, 3 tests, 0")):
            code, output = self.run_tests(*arguments)
            self.assertEqual(code, 0, output)
            self.assertIn(summary, output)

    def test_a_failure_is_shown_and_ends_with_an_error(self) -> None:
        self.add("tests/test_bad.py", "    def test_x(self): self.fail('visible reason')\n")
        code, output = self.run_tests()
        self.assertEqual(code, 1)
        self.assertIn("visible reason", output)

    def test_on_github_a_failure_is_also_an_annotation(self) -> None:
        self.add("tests/test_bad.py", "    def test_x(self): self.fail('100% visible')\n")
        self.assertNotIn("::error", self.run_tests()[1])
        output = self.run_tests(on_github=True)[1]
        annotations = [line for line in output.splitlines() if line.startswith("::")]
        self.assertEqual(len(annotations), 1, output)
        self.assertTrue(annotations[0].startswith("::error file=tests/test_bad.py::"), annotations)
        # A line of a command ends the command, so a line break is written as a code, and so is the sign of a code.
        self.assertIn("AssertionError: 100%25 visible%0A", annotations[0])

    def test_a_file_without_tests_or_a_wrong_filter_is_not_a_success(self) -> None:
        self.assertEqual(self.run_tests("nothing-like-this")[0], 2)
        self.add("tests/test_empty.py", "    pass\n")
        self.assertEqual(self.run_tests()[0], 1)

    def test_a_skipped_test_is_named_and_can_be_forbidden(self) -> None:
        self.add("tests/test_left.py", "    @unittest.skip('no database here')\n    def test_x(self): pass\n    def test_y(self): pass\n")
        self.add("tests/test_part.py", "    def test_z(self):\n        print('noise', end='', flush=True)\n"
                 "        with self.subTest(part='second'): self.skipTest('no package here')\n")
        for arguments, expected in (((), 0), (("--no-skips",), 1)):
            code, output = self.run_tests(*arguments)
            self.assertEqual(code, expected, output)
            self.assertIn("2 skipped", output)
            self.assertIn("T.test_x: no database here", output)
            self.assertIn("T.test_z (part='second'): no package here", output)
        self.assertEqual(self.run_tests("--no-skips", "test_first")[0], 0)

    def test_a_split_file_runs_each_of_its_tests_once(self) -> None:
        self.add("tests/test_long.py", "".join(f"    def test_{n}(self): pass\n" for n in range(5)), extra="TEST_SHARDS = 2\n")
        code, output = self.run_tests("test_long")
        self.assertEqual(code, 0, output)
        self.assertIn("1 files, 5 tests, 0", output)


if __name__ == "__main__":
    unittest.main()
