#!/usr/bin/env python3
"""Run the repository's tests, every file in its own process, several at a time.

Two levels, told apart by the file name:
  test_*.py   level 1, the most important: contracts, security, data loss, main paths
  extra_*.py  level 2, less important: rare inputs, wording, presentation

A skipped test checked nothing, so it is always named; with --no-skips it is a failure.

usage: run_tests.py [--level 1|2|all] [--jobs N] [--no-skips] [TEXT ...]   (TEXT: only paths containing it)
"""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src"
PREFIXES = {"1": ("test_",), "2": ("extra_",), "all": ("test_", "extra_")}
SKIPPED_DIRECTORIES = {"node_modules", "__pycache__", "build", ".git"}
TIMEOUT_SECONDS = 300
ANNOTATION_LENGTH = 3500
# unittest itself, and after it a line for every skipped test: its own summary only counts them.
UNITTEST = """import sys, unittest
result = unittest.main(module=None, argv=["unittest", *sys.argv[1:]], exit=False).result
for test, reason in result.skipped:
    print(f"\\nSKIPPED {test.id()}: {reason}", flush=True)
sys.exit(not result.wasSuccessful())
"""
SKIPPED_LINE = re.compile(r"^SKIPPED (.*)\n", re.MULTILINE)


def test_files(level: str, texts: list[str]) -> list[Path]:
    """tests/ of the repository and of every module, the largest files first."""
    found = []
    for directory, names, files in os.walk(ROOT):
        names[:] = sorted(name for name in names if name not in SKIPPED_DIRECTORIES and not name.startswith("."))
        if Path(directory).name == "tests":
            found += [Path(directory, name) for name in files if name.startswith(PREFIXES[level]) and name.endswith(".py")]
    chosen = [path for path in found if all(text in str(path.relative_to(ROOT)) for text in texts)]
    return sorted(chosen, key=lambda path: (-path.stat().st_size, str(path)))


def parts(path: Path) -> list[list[str]]:
    """Test names of each process; a file with TEST_SHARDS = N is split into N, others run whole ([[]])."""
    source = path.read_text(encoding="utf-8")
    shards = re.search(r"^TEST_SHARDS = (\d+)", source, re.MULTILINE)
    if not shards:
        return [[]]
    names = [f"{node.name}.{item.name}" for node in ast.parse(source).body if isinstance(node, ast.ClassDef)
             for item in node.body if isinstance(item, ast.FunctionDef) and item.name.startswith("test")]
    return [names[index::int(shards.group(1))] for index in range(min(int(shards.group(1)), len(names)))]


def run(job: tuple[Path, list[str]]) -> tuple[Path, bool, int, float, str]:
    path, names = job
    # Tests of a module are imported from src (relative packages), repository tests from the root.
    base = SOURCE if path.is_relative_to(SOURCE) else ROOT
    module = ".".join(path.relative_to(base).with_suffix("").parts)
    targets = [f"{module}.{name}" for name in names] or [module]
    environment = {**os.environ, "PYTHONPATH": str(SOURCE), "PYTHONDONTWRITEBYTECODE": "1"}
    started = time.monotonic()
    try:
        result = subprocess.run([sys.executable, "-c", UNITTEST, *targets], cwd=base, env=environment,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
        output, passed = result.stdout + result.stderr, result.returncode == 0
    except subprocess.TimeoutExpired:
        output, passed = f"stopped after {TIMEOUT_SECONDS} s", False
    count = re.search(r"^Ran (\d+) tests?", output, re.MULTILINE)
    # A file without tests is a mistake, not a success.
    number = int(count.group(1)) if count else 0
    return path, passed and number > 0, number, time.monotonic() - started, output


def annotation(path: Path, output: str) -> str:
    """The end of the output as an annotation of GitHub, which anyone can read; its logs need an account."""
    text = output.strip()[-ANNOTATION_LENGTH:]
    for character, code in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A")):
        text = text.replace(character, code)
    return f"::error file={path.relative_to(ROOT)}::{text}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--level", choices=tuple(PREFIXES), default="1", help="1 (default), 2 or all")
    parser.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    parser.add_argument("--no-skips", action="store_true", help="a skipped test is a failure")
    parser.add_argument("texts", nargs="*", metavar="TEXT", help="only files whose path contains every TEXT")
    options = parser.parse_args()
    files = test_files(options.level, options.texts)
    if not files:
        print("no test files match", file=sys.stderr)
        return 2
    started, failed, skipped, total = time.monotonic(), [], [], 0
    with ThreadPoolExecutor(max_workers=max(1, options.jobs)) as pool:
        for path, passed, number, seconds, output in pool.map(run, [(path, names) for path in files for names in parts(path)]):
            total += number
            skips = [(path, line) for line in SKIPPED_LINE.findall(output)]
            skipped += skips
            passed = passed and not (options.no_skips and skips)
            print(f"{'ok  ' if passed else 'FAIL'} {number:4d} {seconds:6.1f}s  {path.relative_to(ROOT)}", flush=True)
            if not passed:
                failed.append((path, output))
    for path, output in failed:
        print(f"\n===== {path.relative_to(ROOT)}\n{SKIPPED_LINE.sub('', output).strip()}")
        if os.environ.get("GITHUB_ACTIONS"):
            print(annotation(path, output))
    if skipped:
        print("\nskipped, so NOT checked:")
    for path, line in skipped:
        print(f"  {path.relative_to(ROOT)}: {line}")
    print(f"\n{len(files)} files, {total} tests, {len({path for path, _ in failed})} files failed, {len(skipped)} skipped, {time.monotonic() - started:.1f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
