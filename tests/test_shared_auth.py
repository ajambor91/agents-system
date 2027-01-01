"""The TypeScript of the services: the twin of lib.authorization judges the shared cases the same way, and the guarded services keep their word."""
from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import unittest

STACK = Path(__file__).resolve().parents[1] / "src/agents_data_backend/docker/docker_files"
# Packages with tests; the least number that has to pass, so that a test left out is noticed.
PACKAGES = {"shared-auth": 19, "shared-service": 11, "app-office": 28, "app-data": 14, "app-comm": 34}


def finish(process: subprocess.Popen[str]) -> str:
    """What the process said; one that hangs is killed, which its exit code shows."""
    try:
        return process.communicate(timeout=60)[0]
    except subprocess.TimeoutExpired:
        process.kill()
        return process.communicate()[0] + "\nkilled: it did not finish within 60 s"


class NodeTests(unittest.TestCase):
    def test_every_package_with_tests_is_listed(self) -> None:
        self.assertEqual(set(PACKAGES), {path.parent.name for path in STACK.glob("*/tests") if path.parent.name != "node_modules"})

    def test_node_tests(self) -> None:
        """Node.js runs the TypeScript sources itself, so nothing has to be built first."""
        node = shutil.which("node")
        if node is None:
            self.fail("node is missing: the TypeScript half of the authorization was NOT checked")
        if not (STACK / "node_modules").is_dir():
            self.fail(f"the TypeScript half of the authorization was NOT checked; run first: npm ci --prefix {STACK.relative_to(STACK.parents[3])}")
        # All at once; each package answers for itself below.
        running = {name: subprocess.Popen([node, "--no-warnings", "--conditions=development", "--test", "--test-reporter=tap",
                                           *sorted(str(path) for path in (STACK / name / "tests").glob("*.test.ts"))],
                                          cwd=STACK / name, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for name in PACKAGES}
        outputs = {name: (finish(process), process.returncode) for name, process in running.items()}
        for name, (output, code) in outputs.items():
            with self.subTest(package=name):
                self.assertEqual(0, code, output[-4000:])
                self.assertGreaterEqual(int(re.search(r"^# pass (\d+)", output, re.MULTILINE).group(1)), PACKAGES[name])
            # A line of its own for every test that Node.js left out, so that the runner can name it.
            for title, reason in re.findall(r"^ok \d+ - (.*) # SKIP ?(.*)$", output, re.MULTILINE):
                with self.subTest(package=name, test=title):
                    self.skipTest(reason or "no reason given")

    @unittest.skipUnless((STACK / "node_modules/.bin/tsc").exists(), "npm install was not run in docker_files")
    def test_types(self) -> None:
        result = subprocess.run([str(STACK / "node_modules/.bin/tsc"), "-p", "tsconfig.check.json"],
                                cwd=STACK, capture_output=True, text=True, timeout=120)
        self.assertEqual(0, result.returncode, result.stdout)


if __name__ == "__main__":
    unittest.main()
