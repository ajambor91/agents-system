"""Installation refuses a doubtful source before any change; an interrupted removal can be finished."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager_runtime.app.enums import AgentStatus
from agents_manager_runtime.app.exceptions import AgentDataNotExists
from agents_manager_runtime.app.services import InstallerService, RemovingService
from agents_manager_runtime.tests.test_agent_registry import CONFIG


class InstallGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.system, self.runtime, self.data = MagicMock(), MagicMock(), MagicMock()
        self.data.get_agent_data.return_value = CONFIG
        self.installer = InstallerService(MagicMock(), MagicMock(), self.system, self.runtime, self.data, MagicMock(), MagicMock())

    def assertRefused(self, text: str, *arguments) -> None:
        result = self.installer.install(*arguments)
        self.assertEqual(result.status, AgentStatus.INSTALLING_INSTALLATION_ERROR)
        self.assertIn(text, str(result.exceptions["installation"]))
        self.system.create_agent_user.assert_not_called()
        self.system.move_aside.assert_not_called()
        self.runtime.remove_agent.assert_not_called()
        self.data.create_target_path.assert_not_called()

    def test_a_relative_path_is_refused(self) -> None:
        # Relative to /opt/agents-system, where this service works, not to the user's directory.
        self.assertRefused("bezwzględna", "./agents/tester", True)
        self.data.get_agent_data.assert_not_called()

    def test_another_agent_than_the_named_one_is_refused_also_with_force(self) -> None:
        self.assertRefused("a nie mimir", "/agents/tester", True, "mimir")

    def test_an_installed_agent_is_refused_also_with_force(self) -> None:
        self.data.is_agent_exists.return_value = True
        self.assertRefused("", "/agents/tester", True, "tester")


class RemovalTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.files = Path(temporary.name) / "tester"
        self.files.mkdir()
        self.calls = MagicMock()
        self.calls.data.get_agents_path.return_value = str(self.files)
        self.calls.data.get_agent_data.return_value = CONFIG
        self.calls.data.get_source_path.return_value = self.files
        self.calls.temp.get_temp_path.return_value = None
        self.calls.runtime.agent_exists.return_value = True
        self.service = RemovingService(self.calls.temp, self.calls.system, self.calls.runtime, self.calls.data,
                                       self.calls.shell, self.calls.tools)

    def steps(self) -> list[str]:
        wanted = ("tools.remove", "shell.revoke_shell_access", "system.remove_agent_user", "runtime.remove_agent",
                  "runtime.finish_pending_deletion", "data.remove_data", "data.remove_agent_data")
        return list(dict.fromkeys(entry[0] for entry in self.calls.mock_calls if entry[0] in wanted))

    def test_access_goes_first_and_the_registry_entry_last(self) -> None:
        self.assertEqual(self.service.remove("tester").status, AgentStatus.REMOVING_REMOVED)
        self.assertEqual(self.steps(), ["tools.remove", "shell.revoke_shell_access", "system.remove_agent_user",
                                        "runtime.remove_agent", "data.remove_data", "data.remove_agent_data"])

    def test_a_failed_step_keeps_the_entry_so_the_removal_can_be_repeated(self) -> None:
        self.calls.runtime.remove_agent.side_effect = RuntimeError("gateway is down")
        result = self.service.remove("tester")
        self.assertEqual((result.status, result.break_status),
                         (AgentStatus.REMVIGN_REMOVED_ERROR, AgentStatus.REMOVING_REMOVE_USER))
        self.calls.data.remove_agent_data.assert_not_called()
        self.calls.reset_mock(side_effect=True)
        self.calls.system.remove_agent_user.side_effect = FileNotFoundError("no account")
        self.assertEqual(self.service.remove("tester").status, AgentStatus.REMOVING_REMOVED)
        self.calls.data.remove_agent_data.assert_called_once_with("tester")

    def test_an_agent_already_gone_from_openclaw_does_not_block_the_rest(self) -> None:
        self.calls.runtime.agent_exists.return_value = False
        self.assertEqual(self.service.remove("tester").status, AgentStatus.REMOVING_REMOVED)
        self.calls.runtime.remove_agent.assert_not_called()
        self.calls.runtime.finish_pending_deletion.assert_called_once_with("tester")

    def test_a_removal_interrupted_after_the_files_can_be_finished(self) -> None:
        self.files.rmdir()
        self.calls.data.get_agent_data.side_effect = FileNotFoundError("config.json")
        self.assertEqual(self.service.remove("tester").status, AgentStatus.REMOVING_REMOVED)
        self.assertEqual(self.steps(), ["tools.remove", "shell.revoke_shell_access", "system.remove_agent_user",
                                        "runtime.remove_agent", "data.remove_agent_data"])

    def test_an_account_that_cannot_be_removed_stops_the_removal(self) -> None:
        self.calls.system.remove_agent_user.side_effect = ValueError("Cannot remove a root account")
        self.assertEqual(self.service.remove("tester").status, AgentStatus.REMVIGN_REMOVED_ERROR)
        self.assertEqual(self.steps(), ["tools.remove", "shell.revoke_shell_access", "system.remove_agent_user"])

    def test_an_unknown_agent_changes_nothing(self) -> None:
        self.calls.data.get_agents_path.side_effect = AgentDataNotExists("Agent nobody nie jest zainstalowany")
        result = self.service.remove("nobody")
        self.assertEqual(result.status, AgentStatus.REMVIGN_REMOVED_ERROR)
        self.assertEqual(self.steps(), [])


if __name__ == "__main__":
    unittest.main()
