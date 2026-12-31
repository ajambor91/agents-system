from __future__ import annotations

import json
import tomllib
import unittest
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
FIXED_ENTRYPOINTS = {
    "agents_system": "src/agents_system/__main__.py",
    "runtime": "src/_runtime/__main__.py",
    "agents_manager_runtime": "src/agents_manager_runtime/__main__.py",
    "agents_system_cli": "src/agents_system_cli/__main__.py",
    "agents_manager": "src/agents_manager/__main__.py",
    "agents_data": "src/agents_data/__main__.py",
    "agents_data_backend": "src/agents_data_backend/__main__.py",
    "agents_shell": "src/agents_shell/__main__.py",
    "agents_ipc_office": "src/agents_ipc_office/__main__.py",
    "agents_data_office": "src/agents_data_office/__main__.py",
    "agents_services_runtime": "src/agents_services_runtime/runtime/__main__.py",
}


class ArchitectureContractTests(unittest.TestCase):
    def test_manager_runtime_package_and_module_manifest_agree(self) -> None:
        root = REPOSITORY_ROOT / "src" / "agents_manager_runtime"
        package = tomllib.loads((root / "pyproject.toml").read_text())
        manifest = json.loads(
            (root / "resources" / "agents_manager_runtime.module.json").read_text()
        )
        self.assertEqual(package["project"]["name"], "agents_manager_runtime")
        self.assertEqual(manifest["module_name"], "agents_manager_runtime")
        self.assertEqual(
            package["tool"]["setuptools"]["package-dir"],
            {"agents_manager_runtime": "."},
        )
        self.assertFalse((REPOSITORY_ROOT / "src" / "agents_data_runtime").exists())

    def test_fixed_application_entrypoints_exist(self) -> None:
        for application, relative_path in FIXED_ENTRYPOINTS.items():
            with self.subTest(application=application):
                self.assertTrue((REPOSITORY_ROOT / relative_path).is_file())

    def test_manifest_uses_fixed_entrypoints(self) -> None:
        manifest = json.loads((REPOSITORY_ROOT / "manifest.json").read_text())
        declared = {
            application["id"]: application["entrypoint"]
            for application in manifest["applications"]
        }
        self.assertEqual(FIXED_ENTRYPOINTS, declared)

    def test_every_runtime_process_has_a_gate(self) -> None:
        """Without a gate whoever reaches the socket may call every method."""
        entrypoints = [REPOSITORY_ROOT / "src/_runtime/__main__.py", REPOSITORY_ROOT / "src/agents_manager_runtime/__main__.py",
                       *(REPOSITORY_ROOT / "src").glob("*/runtime/__main__.py")]
        self.assertGreaterEqual(len(entrypoints), 5)
        for entrypoint in entrypoints:
            with self.subTest(entrypoint=entrypoint.relative_to(REPOSITORY_ROOT)):
                self.assertRegex(entrypoint.read_text(), r"gate ?= ?IpcGate(\.for_runtime)?\(")

    def test_hyphenated_source_trees_do_not_exist(self) -> None:
        for name in ("agents-system", "agents-manager", "agents-data", "agents-manager-runtime", "agents-data-backend", "app" + "_api"):
            self.assertFalse((REPOSITORY_ROOT / "src" / name).exists())

    def test_agents_system_cli_uses_application_and_service_layers(self) -> None:
        root = REPOSITORY_ROOT / "src" / "agents_system_cli"
        self.assertTrue((root / "app" / "application.py").is_file())
        for service in ("module_dispatcher.py", "module_loader.py", "flag_parser.py", "renderer.py"):
            self.assertTrue((root / "app" / "services" / service).is_file())
        for flat_module in ("application.py", "control_plane.py", "manifests.py", "models.py", "renderer.py"):
            self.assertFalse((root / flat_module).exists())

    def test_host_wrappers_use_canonical_entrypoints(self) -> None:
        for wrapper in (REPOSITORY_ROOT / "host_scripts").glob("*.sh"):
            with self.subTest(wrapper=wrapper.name):
                content = wrapper.read_text()
                expected = "python3 -m agents_system_cli" if wrapper.name == "asystem.sh" else "src/install/__main__.py"
                self.assertIn(expected, content)

    def test_architecture_links_both_merge_plans(self) -> None:
        architecture = (REPOSITORY_ROOT / "ARCHITECTURE.md").read_text()
        self.assertIn("AGENT_MANAGER_MERGE.md", architecture)
        self.assertIn("COMMUNICATION_STACK_MERGE.md", architecture)


    def test_migrated_applications_use_application_layers(self) -> None:
        self.assertTrue(
            (REPOSITORY_ROOT / "src" / "agents_manager" / "app" / "application.py").is_file()
        )
        self.assertTrue(
            (REPOSITORY_ROOT / "src" / "agents_data" / "app" / "application.py").is_file()
        )
        self.assertTrue(
            (REPOSITORY_ROOT / "src" / "agents_manager_runtime" / "app" / "application.py").is_file()
        )

    def test_agent_resources_migrated_and_executor_plugin_removed(self) -> None:
        self.assertTrue((REPOSITORY_ROOT / "agents" / "shared" / "scripts").is_dir())
        self.assertFalse((REPOSITORY_ROOT / "agents" / "agents.py").exists())
        # Agent commands go through agents-shell; the agent_exec OpenClaw plugin is gone.
        self.assertFalse((REPOSITORY_ROOT / "provider_plugins").exists())


if __name__ == "__main__":
    unittest.main()
