"""Contract tests for the shared runtime systemd unit template."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "resources" / "system.template.service"


class ServiceTemplateTests(unittest.TestCase):
    def test_manager_template_renders_to_valid_root_service(self) -> None:
        content = (ROOT / 'resources/manager.template.service').read_text()
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            values = {
                'APP_DIR': str(ROOT), 'APP_NAME': 'agents-system-manager',
                'INSTALL_MODE': 'system', 'USER_SYSTEM': 'root',
                'USER_SYSTEM_HOME': '/root', 'PYTHON_BIN': sys.executable,
                'APP_CONFIG_DIR': str(base), 'APP_DATA_DIR': str(base),
                'APP_RUNTIME_DIR': str(base), 'APP_ENV_PATH': str(base / 'app_env.json'),
                'MODULES_MANIFEST_PATH': str(base / 'modules.json'),
                'SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET': str(base / 'manager.sock'),
                'SYSTEM_AGENT_MANAGER_RUNTIME_PID': str(base / 'manager.pid'),
            }
            for name, value in values.items():
                content = content.replace('{{' + name + '}}', value)
            self.assertNotIn('{{', content)
            self.assertIn('User=root\nGroup=root\n', content)
            self.assertIn('ExecStart=' + sys.executable + ' -u -m agents_manager_runtime', content)
            unit = base / 'agents-system-manager.service'
            unit.write_text(content)
            result = subprocess.run(['systemd-analyze', 'verify', str(unit)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_docker_template_renders_to_valid_root_service(self) -> None:
        content = (ROOT / 'resources/docker.template.service').read_text()
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            values = {
                'APP_DIR': str(ROOT), 'APP_NAME': 'agents-system-docker',
                'INSTALL_MODE': 'system', 'USER_SYSTEM': 'root', 'USER_GROUP': 'root',
                'PYTHON_BIN': sys.executable,
                'APP_CONFIG_DIR': str(base), 'APP_DATA_DIR': str(base),
                'APP_RUNTIME_DIR': str(base), 'APP_ENV_PATH': str(base / 'app_env.json'),
                'SYSTEM_DOCKER_RUNTIME_SOCKET': str(base / 'docker.sock'),
            }
            for name, value in values.items():
                content = content.replace('{{' + name + '}}', value)
            self.assertNotIn('{{', content)
            self.assertIn('User=root\nGroup=root\n', content)
            self.assertIn('ExecStart=' + sys.executable + ' -u -m agents_data_backend.runtime', content)
            self.assertIn('AGENTS_MANAGER_LOG_LEVEL=INFO', content)
            self.assertIn('StandardError=journal', content)
            unit = base / 'agents-system-docker.service'
            unit.write_text(content)
            result = subprocess.run(['systemd-analyze', 'verify', str(unit)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_shell_template_renders_to_valid_root_service(self) -> None:
        content = (ROOT / 'resources/shell.template.service').read_text()
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            values = {
                'APP_DIR': str(ROOT), 'APP_NAME': 'agents-system-shell',
                'INSTALL_MODE': 'system', 'USER_SYSTEM': 'root', 'USER_GROUP': 'root',
                'PYTHON_BIN': sys.executable,
                'APP_CONFIG_DIR': str(base), 'APP_DATA_DIR': str(base),
                'APP_RUNTIME_DIR': str(base), 'APP_ENV_PATH': str(base / 'app_env.json'),
                'SYSTEM_SHELL_RUNTIME_DIR': str(base / 'shell'),
                'SYSTEM_SHELL_RUNTIME_SOCKET': str(base / 'shell' / 'shell.sock'),
                'AGENTS_SHELL_PATH': '/usr/local/bin/agents-shell',
            }
            for name, value in values.items():
                content = content.replace('{{' + name + '}}', value)
            self.assertNotIn('{{', content)
            self.assertIn('User=root\nGroup=root\n', content)
            self.assertIn('ExecStart=' + sys.executable + ' -u -m agents_shell.runtime', content)
            # no_new_privs is set per command; on the unit it would cost the runtime CAP_SETUID.
            self.assertIn('NoNewPrivileges=false', content)
            self.assertIn('RestrictSUIDSGID=true', content)
            # Agents reach the socket through its own 0755 directory.
            self.assertIn(f'ExecStartPre=/usr/bin/install -d -m 0755 -o root -g root {base / "shell"}', content)
            # Commands run as the caller and must be able to write where the caller may.
            self.assertNotIn('ProtectHome=', content)
            self.assertNotIn('ProtectSystem=strict', content)
            unit = base / 'agents-system-shell.service'
            unit.write_text(content)
            result = subprocess.run(['systemd-analyze', 'verify', str(unit)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_services_template_renders_to_a_valid_service_without_root(self) -> None:
        content = (ROOT / 'resources/services.template.service').read_text()
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            values = {
                'APP_DIR': str(ROOT), 'APP_NAME': 'agents-system-services',
                'INSTALL_MODE': 'system', 'USER_SYSTEM': 'user-system', 'USER_GROUP': 'user-group',
                'PYTHON_BIN': sys.executable, 'SERVICES_ACCOUNT': 'agents-services',
                'APP_CONFIG_DIR': str(base), 'APP_DATA_DIR': str(base),
                'APP_RUNTIME_DIR': str(base), 'APP_ENV_PATH': str(base / 'app_env.json'),
                'SYSTEM_SERVICES_RUNTIME_DIR': str(base / 'services'),
                'SYSTEM_SERVICES_RUNTIME_SOCKET': str(base / 'services' / 'services.sock'),
            }
            for name, value in values.items():
                content = content.replace('{{' + name + '}}', value)
            self.assertNotIn('{{', content)
            self.assertIn('User=agents-services\nGroup=agents-services\nSupplementaryGroups=user-system\n', content)
            self.assertIn('ExecStart=' + sys.executable + ' -u -m agents_services_runtime.runtime', content)
            for line in ('NoNewPrivileges=true', 'CapabilityBoundingSet=', 'ProtectSystem=strict', 'IPAddressDeny=any', 'IPAddressAllow=localhost'):
                self.assertIn(line + '\n', content)
            self.assertIn(f'ReadWritePaths={base / "services"}\n', content)
            unit = base / 'agents-system-services.service'
            unit.write_text(content)
            result = subprocess.run(['systemd-analyze', 'verify', str(unit)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_template_runs_only_the_shared_runtime(self) -> None:
        content = TEMPLATE.read_text(encoding="utf-8")

        exec_start = [line for line in content.splitlines() if line.startswith("ExecStart=")]
        self.assertEqual(exec_start, ["ExecStart={{PYTHON_BIN}} -u {{APP_DIR}}/src/_runtime/__main__.py"])
        self.assertNotIn("src/agents_system_cli/__main__.py", content)
        self.assertNotIn("src/agents_manager/__main__.py", content)
        self.assertNotIn("src/agents_system/__main__.py", content)

    def test_template_declares_identity_paths_and_future_apps_manifest(self) -> None:
        content = TEMPLATE.read_text(encoding="utf-8")
        required = {
            "INSTALL_MODE",
            "APP_NAME",
            "USER_SYSTEM",
            "USER_GROUP",
            "USER_SYSTEM_HOME",
            "APP_DIR",
            "APP_CONFIG_DIR",
            "APP_DATA_DIR",
            "APP_RUNTIME_DIR",
            "APP_RUNTIME_PATH",
            "APP_ENV_PATH",
            "MODULES_MANIFEST_PATH",
            "PYTHON_BIN",
        }
        placeholders = set(re.findall(r"\{\{([A-Z][A-Z0-9_]*)\}\}", content))

        self.assertEqual(placeholders, required)
        self.assertIn('Environment="MODULES_MANIFEST_PATH={{MODULES_MANIFEST_PATH}}"', content)
        self.assertNotIn("ConditionPathExists={{MODULES_MANIFEST_PATH}}", content)
        self.assertIn("Restart=on-failure", content)


if __name__ == "__main__":
    unittest.main()
