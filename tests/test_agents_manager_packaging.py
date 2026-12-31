"""The declared packages of the manager and its runtime are the ones that exist, and the wheels import."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("agents_manager", "agents_manager_runtime")


class ManagerPackagingTests(unittest.TestCase):
    def test_every_package_with_code_is_declared(self) -> None:
        for name in PACKAGES:
            with self.subTest(name):
                source = ROOT / "src" / name
                present = {".".join((name, *path.parent.relative_to(source).parts)) for path in source.rglob("__init__.py")
                           if "tests" not in path.parts and "build" not in path.parts}
                declared = tomllib.loads((source / "pyproject.toml").read_text())["tool"]["setuptools"]["packages"]
                self.assertEqual(set(declared), present)

    def test_the_wheels_hold_the_manifest_and_import(self) -> None:
        for name in PACKAGES:
            with self.subTest(name), tempfile.TemporaryDirectory() as temporary:
                base = Path(temporary)
                source, target = base / "source", base / "installed"
                shutil.copytree(ROOT / "src" / name, source,
                                ignore=shutil.ignore_patterns("__pycache__", "*.egg-info", "build", "tests"))
                (base / "wheels").mkdir()
                subprocess.run([sys.executable, "-c", "from setuptools.build_meta import build_wheel; import sys; build_wheel(sys.argv[1])",
                                str(base / "wheels")], cwd=source, capture_output=True, text=True, check=True)
                with zipfile.ZipFile(next((base / "wheels").glob("*.whl"))) as archive:
                    self.assertIn(f"{name}/resources/{name}.module.json", archive.namelist())
                    archive.extractall(target)
                environment = {**os.environ, "PYTHONPATH": os.pathsep.join((str(target), str(ROOT / "src"))),
                               "PYTHONDONTWRITEBYTECODE": "1"}
                result = subprocess.run([sys.executable, "-c", f"import {name}.app.application as a; print(a.__file__)"],
                                        cwd=base, env=environment, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(str(target), result.stdout)

    def test_the_metadata_names_an_existing_class(self) -> None:
        metadata = json.loads((ROOT / "src/agents_manager/meta.json").read_text())
        application = metadata["application"]
        module = __import__(f"agents_manager.{application['module']}", fromlist=["_"])
        self.assertTrue(isinstance(getattr(module, application["class"]), type))


if __name__ == "__main__":
    unittest.main()
