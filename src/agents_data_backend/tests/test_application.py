"""Application layer: help/execute contract, command dispatch, runtime and CLI loading."""
from __future__ import annotations

import importlib
import json
from importlib.machinery import ModuleSpec
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_data_backend.app.application import DataBackendApplication
from agents_data_backend.tests.test_docker_stack import StackTestCase, reset_singletons

MODULE_DIR = SRC / "agents_data_backend"
MANIFEST = json.loads((MODULE_DIR / "resources" / "agents_data_backend.module.json").read_text())


class Configuration:
    """No root Docker runtime socket: DockerService falls back to the local manager."""
    MODULES_DIR = str(SRC)
    SYSTEM_DOCKER_RUNTIME_SOCKET = "/nonexistent/agents-system-test/docker.sock"
    MAX_MESSAGE_BYTES_BASE = "1024"
    MAX_MESSAGE_BYTES_MULTIPLIER = "1024"
    USER_GROUP = "root"


class ApplicationTests(StackTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.app = DataBackendApplication(Configuration(), MANIFEST)

    def test_every_manifest_command_is_dispatched(self) -> None:
        names = sorted(command["name"] for command in MANIFEST["commands"])
        self.assertEqual(names, self.app._app_service.command_names)

    def test_every_command_has_a_required_flag(self) -> None:
        # asystem renders help for a command given without flags.
        for command in MANIFEST["commands"]:
            with self.subTest(command=command["name"]):
                self.assertTrue(any(flag["required"] for flag in command["flags"]))

    def test_execute_runs_and_reports_status(self) -> None:
        result = self.app.execute("docker_up", {"recreate": False, "health_timeout": 5})
        self.assertEqual(result["health"]["overall"], "healthy")
        self.assertEqual(self.app.execute("docker_status")["health"]["overall"], "healthy")
        self.assertEqual(self.app.execute("docker_stop", {"timeout": 3})["stopped"], ["beta", "alpha"])

    def test_a_container_that_did_not_start_makes_the_command_fail(self) -> None:
        service = self.app._app_service._docker_service
        for failed, status in ([{"name": "beta", "reason": "unhealthy"}], "failed"), ([], "completed"):
            with self.subTest(status), patch.object(service, "run", return_value={"started": ["alpha"], "failed": failed}):
                result = self.app.execute("docker_up", {})
            self.assertEqual((result["status"], result["started"], result["failed"]), (status, ["alpha"], failed))

    def test_remove_requires_force(self) -> None:
        self.app.execute("docker_up")
        refused = self.app.execute("docker_remove", {})
        self.assertEqual((refused["status"], refused["error"]), ("failed", "PermissionError"))
        self.assertIn("beta", self.client.containers.items)
        removed = self.app.execute("docker_remove", {"force": True})
        self.assertEqual(removed["removed"]["container"], ["beta", "alpha"])

    def test_unknown_command_and_invalid_flag_return_errors(self) -> None:
        self.assertEqual(self.app.execute("exec")["error"], "LookupError")
        self.assertEqual(self.app.execute("docker_stop", {"timeout": "soon"})["error"], "ValueError")

    def test_help(self) -> None:
        self.assertEqual(self.app.help(), MANIFEST)
        self.assertEqual(self.app.help("docker_up")["command"]["name"], "docker_up")
        self.assertEqual(self.app.help("nope"), {"message": "Method not found"})


class DockerUnavailableTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_singletons()
        self.addCleanup(reset_singletons)

    def test_application_builds_and_commands_fail_without_daemon(self) -> None:
        with patch("docker.from_env", side_effect=Exception("daemon down")):
            app = DataBackendApplication(Configuration(), MANIFEST)
            result = app.execute("docker_status")
        self.assertEqual((result["status"], result["details"]), ("failed", "daemon down"))


class LoadingTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_singletons()
        self.addCleanup(reset_singletons)

    def test_runtime_loads_class_from_meta_json(self) -> None:
        meta = json.loads((MODULE_DIR / "meta.json").read_text())
        package_name = f"runtime_plugin_{meta['namespace']}"
        package = ModuleType(package_name)
        package.__path__ = [str(MODULE_DIR)]
        package.__spec__ = ModuleSpec(package_name, None, is_package=True)
        with patch.dict(sys.modules, {package_name: package}):
            module = importlib.import_module(f"{package_name}.{meta['application']['module']}")
            application_class = getattr(module, meta["application"]["class"])
            instance = application_class(Configuration(), MANIFEST)
        self.assertTrue(callable(instance.execute) and callable(instance.help))

    def test_cli_fallback_loads_get_main_app(self) -> None:
        from agents_system_cli.app.services.module_loader import ModuleLoader

        section = SimpleNamespace(absolute_module_path=str(MODULE_DIR), module_name="agents_data_backend")
        instance = ModuleLoader(Configuration()).load(section)
        self.assertEqual(type(instance).__name__, "DataBackendApplication")
        self.assertEqual(instance.help()["module_name"], "agents_data_backend")


if __name__ == "__main__":
    unittest.main()
