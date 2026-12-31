"""Leftovers of earlier installations: early error, --force clearing, best-effort cleanup."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager_runtime.app.enums import AgentStatus
from agents_manager_runtime.app.exceptions import AgentDeletionIncompleteError, AgentDeletionPendingError
from agents_manager_runtime.app.models import AgentDTO
from agents_manager_runtime.app.open_claw import OpenClawFacade
from agents_manager_runtime.app.services import (
    ActivityService,
    AgentsService, InstallerService, RemovingService, ShellService, SystemService,
)

INSTALLER = "agents_manager_runtime.app.services.installer_service"


class Configuration:
    AGENTS_SHELL_PATH = "/usr/local/bin/agents-shell"
    AGENT_PERSONALITY_DIR_NAME = "personality"
    AGENT_SCRIPTS_SOURCE_DIR_NAME = "scripts"


class LeftoversTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.home = base / "home" / "tester"
        self.target = base / "data" / "tester"
        self.config = {"schema_version": 1, "kind": "agent-config", "name": "tester", "user": "tester",
                       "model": "m", "home": str(self.home)}
        self.calls = MagicMock()
        self.system = MagicMock()
        self.system.move_aside.side_effect = lambda path: SystemService.move_aside(MagicMock(), path)
        self.runtime = MagicMock()
        self.runtime.agent_exists.return_value = False
        self.runtime.finish_pending_deletion.return_value = False
        self.data = MagicMock()
        self.data.is_agent_exists.return_value = False
        self.data.get_agent_data.return_value = self.config
        self.data.get_target_path.return_value = self.target
        self.shell = MagicMock(spec=ShellService)
        self.shell.shell_for.return_value = Configuration.AGENTS_SHELL_PATH
        for name, mock in (("move_aside", self.system.move_aside), ("remove_agent", self.runtime.remove_agent),
                           ("finish_pending_deletion", self.runtime.finish_pending_deletion),
                           ("remove_data", self.data.remove_data), ("create_target_path", self.data.create_target_path),
                           ("create_agent_user", self.system.create_agent_user)):
            self.calls.attach_mock(mock, name)
        patcher = patch(f"{INSTALLER}.pwd.getpwnam", side_effect=KeyError("tester"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def install(self, force: bool = False) -> AgentDTO:
        installer = InstallerService(Configuration(), MagicMock(), self.system, self.runtime, self.data, self.shell, MagicMock())
        return installer.install("/agents/tester", force)

    def leave_everything(self) -> None:
        (self.home / "workspace").mkdir(parents=True)
        self.target.mkdir(parents=True)
        self.runtime.agent_exists.return_value = True

    def test_without_force_leftovers_stop_before_any_change(self) -> None:
        self.leave_everything()
        result = self.install()
        self.assertEqual(result.status, AgentStatus.INSTALLING_INSTALLATION_ERROR)
        self.assertEqual(result.break_status, AgentStatus.INSTALLING_CHECKING_AGENT_EXISTS)
        message = str(result.exceptions["installation"])
        for part in (f"katalog domowy {self.home}", "agent OpenClaw tester", f"katalog danych {self.target}", "--force"):
            self.assertIn(part, message)
        self.assertEqual(self.calls.mock_calls, [])
        self.assertTrue(self.home.is_dir())
        cleaned = RemovingService(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()).cleanup(result)
        self.assertEqual(cleaned.clean_status, AgentStatus.CLEANING_NO_NEEDED)

    def test_force_moves_the_home_aside_then_clears_the_rest(self) -> None:
        self.leave_everything()
        result = self.install(force=True)
        self.assertEqual(result.status, AgentStatus.INSTALLING_INSTALLED, result.exceptions)
        names = [entry[0] for entry in self.calls.mock_calls]
        self.assertEqual(names[:5], ["move_aside", "remove_agent", "remove_data", "create_target_path", "create_agent_user"])
        self.assertEqual(self.calls.mock_calls[2].args, (self.target,))
        self.assertFalse(self.home.exists())
        [moved] = result.moved_aside
        self.assertTrue(Path(moved).name.startswith("tester.stale-"))
        self.assertTrue((Path(moved) / "workspace").is_dir(), "nothing is deleted")
        self.assertEqual(result.to_dict()["moved_aside"], [moved])

    def test_clean_host_runs_no_clearing(self) -> None:
        result = self.install(force=True)
        self.assertEqual(result.status, AgentStatus.INSTALLING_INSTALLED)
        names = [entry[0] for entry in self.calls.mock_calls]
        self.assertNotIn("move_aside", names)
        self.assertNotIn("remove_agent", names)
        self.assertIsNone(result.moved_aside)

    def test_force_finishes_a_pending_runtime_deletion(self) -> None:
        self.runtime.finish_pending_deletion.return_value = True
        result = self.install(force=True)
        self.assertEqual(result.status, AgentStatus.INSTALLING_INSTALLED, result.exceptions)
        self.runtime.finish_pending_deletion.assert_called_once_with("tester")
        self.runtime.remove_agent.assert_not_called()

    def test_force_moves_the_home_aside_before_finishing_the_deletion(self) -> None:
        (self.home / "workspace").mkdir(parents=True)
        self.install(force=True)
        names = [entry[0] for entry in self.calls.mock_calls]
        self.assertEqual(names[:2], ["move_aside", "finish_pending_deletion"])

    def test_without_force_a_pending_deletion_is_left_to_add_agent(self) -> None:
        self.runtime.add_agent.side_effect = AgentDeletionPendingError("tester")
        result = self.install()
        self.runtime.finish_pending_deletion.assert_not_called()
        self.assertEqual(result.break_status, AgentStatus.INSTALLING_SET_PRIV)
        message = str(result.exceptions["installation"])
        self.assertIn("niedokończone usunięcie agenta tester", message)
        self.assertIn("--force", message)

    def test_existing_account_is_never_taken_over(self) -> None:
        with patch(f"{INSTALLER}.pwd.getpwnam", return_value=MagicMock()):
            result = self.install(force=True)
        self.assertEqual(result.break_status, AgentStatus.INSTALLING_CHECKING_AGENT_EXISTS)
        self.assertIn("już istnieje", str(result.exceptions["installation"]))
        self.assertEqual(self.calls.mock_calls, [])


class MoveAsideTests(unittest.TestCase):
    def test_renames_with_a_timestamp(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home" / "agent"
            (home / "file").parent.mkdir(parents=True)
            (home / "file").write_text("kept")
            moved = SystemService(MagicMock()).move_aside(home)
            self.assertFalse(home.exists())
            self.assertRegex(moved.name, r"^agent\.stale-\d{8}T\d{6}Z$")
            self.assertEqual((moved / "file").read_text(), "kept")

    def test_refuses_unsafe_paths(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            link = Path(directory) / "link"
            link.symlink_to(directory)
            for path in ("/", "/home", "relative/dir", str(link), str(Path(directory) / "missing")):
                with self.subTest(path), self.assertRaises(ValueError):
                    SystemService(MagicMock()).move_aside(path)


class BestEffortCleanupTests(unittest.TestCase):
    def test_a_failing_step_does_not_stop_the_others(self) -> None:
        system, runtime, data, shell = MagicMock(), MagicMock(), MagicMock(), MagicMock()
        system.remove_agent_user.side_effect = RuntimeError("userdel: /home/tester not owned by tester")
        service = RemovingService(MagicMock(), system, runtime, data, shell, MagicMock())
        agent = AgentDTO(status=AgentStatus.INSTALLING_INSTALLATION_ERROR,
                         break_status=AgentStatus.INSTALLING_AGENBT_RUNTIME_INSTALLED, name="tester",
                         temp_path=Path("/tmp/t"), target_path=Path("/tmp/d"),
                         exceptions={"installation": RuntimeError("boom")})
        result = service.cleanup(agent)
        runtime.remove_agent.assert_called_once_with("tester")
        removed = [call.args[0] for call in data.remove_data.call_args_list]
        self.assertEqual(removed, [Path("/tmp/d"), Path("/tmp/t")])
        data.clean_agent_data.assert_called_once_with("tester")
        self.assertEqual(result.status, AgentStatus.CLEANING_ERROR)
        details = result.to_dict()["exceptions"]
        self.assertIn("not owned", details["cleaning:installing_user_created"])
        self.assertEqual(details["installation"], "boom")
        installer = MagicMock()
        installer.install.return_value = agent
        reported = AgentsService(installer, service, MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(),
                                 ActivityService()).install_agent("/agents/tester", False)
        self.assertEqual(reported["status"], "Agent could not be installed; clean up failed.")

    def test_runtime_agent_is_removed_after_the_account(self) -> None:
        calls = MagicMock()
        system, runtime = MagicMock(), MagicMock()
        calls.attach_mock(system.remove_agent_user, "remove_agent_user")
        calls.attach_mock(runtime.remove_agent, "remove_agent")
        service = RemovingService(MagicMock(), system, runtime, MagicMock(), MagicMock(), MagicMock())
        agent = AgentDTO(status=AgentStatus.INSTALLING_INSTALLATION_ERROR,
                         break_status=AgentStatus.INSTALLING_REMOVED_TEMP, name="tester",
                         temp_path=Path("/tmp/t"), target_path=Path("/tmp/d"),
                         exceptions={"installation": RuntimeError("boom")})
        self.assertEqual(service.cleanup(agent).status, AgentStatus.CLEANING_CLEANED)
        self.assertEqual([entry[0] for entry in calls.mock_calls], ["remove_agent_user", "remove_agent"])

    def test_nothing_to_undo_before_the_first_host_change(self) -> None:
        for status in (AgentStatus.INSTALLING_UNINITIALIZED, AgentStatus.INSTALLING_LOAD_AGENT_DATA,
                       AgentStatus.INSTALLING_CHECKING_AGENT_EXISTS):
            with self.subTest(status.value):
                system = MagicMock()
                service = RemovingService(MagicMock(), system, MagicMock(), MagicMock(), MagicMock(), MagicMock())
                agent = AgentDTO(status=AgentStatus.INSTALLING_INSTALLATION_ERROR, break_status=status, name="tester",
                                 exceptions={"installation": RuntimeError("boom")})
                self.assertEqual(service.cleanup(agent).clean_status, AgentStatus.CLEANING_NO_NEEDED)
                system.remove_agent_user.assert_not_called()


class FacadeAgentExistsTests(unittest.TestCase):
    LISTING = [{"id": "huggin", "workspace": "/home/huggin/workspace"}, {"id": "mimir", "workspace": "/home/mimir"}]

    def facade_returning(self, stdout: str) -> OpenClawFacade:
        facade = OpenClawFacade()
        facade._run_as_user = MagicMock(return_value=MagicMock(stdout=stdout))
        return facade

    def test_reads_ids_from_the_agent_list(self) -> None:
        facade = self.facade_returning(json.dumps(self.LISTING))
        self.assertTrue(facade.agent_exists("mimir"))
        self.assertFalse(facade.agent_exists("sindri"))
        facade._run_as_user.assert_called_with(["openclaw", "agents", "list", "--json"])

    def test_ignores_login_noise_before_the_json(self) -> None:
        facade = self.facade_returning("Welcome!\n" + json.dumps({"agents": self.LISTING}))
        self.assertTrue(facade.agent_exists("huggin"))

    @staticmethod
    def failing(stdout: str) -> RuntimeError:
        return RuntimeError({"err": "bash: no job control", "out": stdout, "det": "Command failed, error code: 1"})

    @staticmethod
    def cli_failure(message: str) -> str:
        return json.dumps({"ok": False, "error": {"type": "cli_error", "message": message}}, indent=2)

    def test_add_agent_reports_a_pending_deletion(self) -> None:
        facade = OpenClawFacade()
        facade._run_as_user = MagicMock(side_effect=self.failing(
            self.cli_failure('agent "mimir" deletion cleanup is still pending')))
        with self.assertRaises(AgentDeletionPendingError):
            facade.add_agent("mimir", Path("/home/mimir"), "m")

    def test_add_agent_passes_other_errors_through(self) -> None:
        facade = OpenClawFacade()
        facade._run_as_user = MagicMock(side_effect=self.failing(self.cli_failure("invalid model")))
        with self.assertRaises(RuntimeError) as raised:
            facade.add_agent("mimir", Path("/home/mimir"), "m")
        self.assertNotIsInstance(raised.exception, AgentDeletionPendingError)

    def test_remove_agent_fails_when_a_path_was_not_cleared(self) -> None:
        output = json.dumps({"agentId": "mimir", "removed": [],
                             "failed": [{"path": "/home/mimir", "reason": "EACCES"}]})
        with self.assertRaises(AgentDeletionIncompleteError) as raised:
            self.facade_returning(output).remove_agent("mimir")
        self.assertEqual(raised.exception.failed_paths, ["/home/mimir"])
        self.assertTrue(self.facade_returning(json.dumps({"removed": [], "failed": []})).remove_agent("mimir"))

    def test_finish_pending_deletion(self) -> None:
        facade = OpenClawFacade()
        facade._run_as_user = MagicMock(side_effect=self.failing(
            self.cli_failure('Agent "mimir" not found. Run openclaw agents list to see configured agents.')))
        self.assertFalse(facade.finish_pending_deletion("mimir"))
        facade._run_as_user.assert_called_with(["openclaw", "agents", "delete", "mimir", "--force", "--json"])
        done = self.facade_returning("Welcome\n" + json.dumps({"agentId": "mimir", "failed": []}))
        self.assertTrue(done.finish_pending_deletion("mimir"))
        other = OpenClawFacade()
        other._run_as_user = MagicMock(side_effect=self.failing(self.cli_failure("gateway unreachable")))
        with self.assertRaises(RuntimeError):
            other.finish_pending_deletion("mimir")

    def test_output_without_json_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            self.facade_returning("nothing here").agent_exists("mimir")


if __name__ == "__main__":
    unittest.main()
