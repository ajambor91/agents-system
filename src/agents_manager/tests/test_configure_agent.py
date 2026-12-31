"""apply-shell, apply-personality and apply-tools are forwarded to agents_manager_runtime."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agents_manager.app.services.app_service import AppService


class ConfigureAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        with patch('agents_manager.app.services.app_service.Socket') as socket_class:
            self.socket = socket_class.return_value
            self.socket.send.return_value = SimpleNamespace(successful=True, result={'status': 'Shell was applied', 'successful': True})
            self.service = AppService(Mock())

    def test_steps_reach_the_runtime_method_with_the_agent_name(self) -> None:
        for method in ('apply_shell', 'apply_personality', 'apply_tools'):
            with self.subTest(method):
                result = self.service.exec(method, {'name': 'mimir'})
                self.socket.send.assert_called_with(method_name=method, kwargs={'agent_name': 'mimir'}, timeout=110)
                self.assertEqual(result['status'], True)

    def test_missing_name_is_an_error_without_a_request(self) -> None:
        self.socket.send.reset_mock()
        result = self.service.exec('apply_shell', {})
        self.assertIs(result['status'], False)
        self.assertIn('-n NAZWA', result['details'])
        self.socket.send.assert_not_called()

    def test_manifest_maps_commands_to_methods(self) -> None:
        import json
        manifest = json.loads((Path(__file__).resolve().parents[1] / 'resources/agents_manager.module.json').read_text())
        methods = {command['name']: command.get('method') for command in manifest['commands']}
        self.assertEqual((methods['apply-shell'], methods['apply-personality'], methods['apply-tools']),
                         ('apply_shell', 'apply_personality', 'apply_tools'))


if __name__ == '__main__':
    unittest.main()
