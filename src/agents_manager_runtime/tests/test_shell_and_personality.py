"""Agent shell step: installation order, cleanup, ShellService checks and on-demand use cases."""
from __future__ import annotations

import os
from functools import partial
from pathlib import Path
import pwd
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, call, patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager_runtime.app.enums import AgentStatus
from agents_manager_runtime.app.models import AgentDTO
from agents_manager_runtime.app.services import (
    ActivityService,
    AgentsService, InstallerService, PersonalityService, RemovingService, ShellService,
)

AGENT_CONFIG = {"schema_version": 1, "kind": "agent-config", "name": "tester", "user": "tester", "model": "m",
                "shell_access": True}
ROOT_SHELL = "/bin/sh"  # root-owned, not writable by others, listed in /etc/shells on every host


class Configuration:
    AGENTS_SHELL_PATH = "/usr/local/bin/agents-shell"
    AGENT_PERSONALITY_DIR_NAME = "personality"
    AGENT_SCRIPTS_SOURCE_DIR_NAME = "scripts"


def app_data(config: dict | None = None) -> MagicMock:
    data = MagicMock()
    data.is_agent_exists.return_value = False
    data.get_agent_data.return_value = dict(config or AGENT_CONFIG)
    data.get_agents_path.return_value = "/var/lib/agents-system/agents/tester"
    data.get_target_path.return_value = Path("/nonexistent/agents-system/tester")
    return data


class InstallerShellStepTests(unittest.TestCase):
    def install(self, config: dict | None = None, fail_on: str | None = None):
        calls = MagicMock()
        shell = MagicMock(spec=ShellService)
        shell.no_login_shell.return_value = "/usr/sbin/nologin"
        shell.default_shell.return_value = Configuration.AGENTS_SHELL_PATH
        # The decisions are real, only the changes of the system are not.
        for decision in ("shell_for", "set_login_shell", "set_shell_access"):
            getattr(shell, decision).side_effect = partial(getattr(ShellService, decision), shell)
        runtime = MagicMock()
        runtime.agent_exists.return_value = False
        system = MagicMock()
        calls.attach_mock(shell.apply_shell, "apply_shell")
        calls.attach_mock(shell.reset_shell, "reset_shell")
        calls.attach_mock(shell.revoke_shell_access, "revoke_shell_access")
        calls.attach_mock(runtime.apply_identity, "apply_identity")
        calls.attach_mock(system.create_agent_user, "create_agent_user")
        tools = MagicMock()
        tools.gateway_user.return_value = "gateway"
        calls.attach_mock(shell.grant_shell_access, "grant_shell_access")
        calls.attach_mock(tools.apply, "apply_tools")
        if fail_on == "apply_shell":
            shell.apply_shell.side_effect = RuntimeError("usermod failed")
        if fail_on == "apply_identity":
            runtime.apply_identity.side_effect = RuntimeError("openclaw failed")
        installer = InstallerService(Configuration(), MagicMock(), system, runtime, app_data(config), shell, tools)
        return installer.install("/agents/tester", False), calls

    def test_shell_is_applied_after_the_account_and_before_the_identity(self) -> None:
        result, calls = self.install()
        self.assertEqual(result.status, AgentStatus.INSTALLING_INSTALLED)
        self.assertEqual(result.shell, Configuration.AGENTS_SHELL_PATH)
        names = [entry[0] for entry in calls.mock_calls]
        self.assertEqual(names, ["create_agent_user", "apply_shell", "grant_shell_access", "apply_identity", "apply_tools"])
        self.assertEqual(calls.mock_calls[2], call.grant_shell_access("tester", "gateway"))
        self.assertEqual(calls.mock_calls[0], call.create_agent_user("tester", "tester", "/home/tester", "/usr/sbin/nologin"))
        self.assertEqual(calls.mock_calls[1], call.apply_shell("tester", Configuration.AGENTS_SHELL_PATH))

    def test_without_the_grant_nothing_is_given(self) -> None:
        for config in ({key: value for key, value in AGENT_CONFIG.items() if key != "shell_access"},
                       {**AGENT_CONFIG, "shell_access": False, "shell": "/bin/bash"}):
            with self.subTest(config):
                result, calls = self.install(config)
                self.assertEqual(result.status, AgentStatus.INSTALLING_INSTALLED, result.exceptions)
                self.assertEqual((result.shell, result.shell_access), ("/usr/sbin/nologin", False))
                self.assertEqual([entry[0] for entry in calls.mock_calls],
                                 ["create_agent_user", "reset_shell", "revoke_shell_access", "apply_identity", "apply_tools"])

    def test_a_malformed_grant_stops_before_any_change(self) -> None:
        result, calls = self.install({**AGENT_CONFIG, "shell_access": "true"})
        self.assertEqual(result.status, AgentStatus.INSTALLING_INSTALLATION_ERROR)
        self.assertIn("shell_access", str(result.exceptions["installation"]))
        self.assertEqual(calls.mock_calls, [])

    def test_shell_from_the_agent_config_wins(self) -> None:
        _, calls = self.install({**AGENT_CONFIG, "shell": "/bin/bash"})
        self.assertIn(call.apply_shell("tester", "/bin/bash"), calls.mock_calls)

    def test_break_status_marks_the_last_finished_step(self) -> None:
        result, _ = self.install(fail_on="apply_shell")
        self.assertEqual(result.status, AgentStatus.INSTALLING_INSTALLATION_ERROR)
        self.assertEqual(result.break_status, AgentStatus.INSTALLING_LINKED_AGENT_PERSONALITY_FILES)
        result, _ = self.install(fail_on="apply_identity")
        self.assertEqual(result.break_status, AgentStatus.INSTALLING_GRANTED_SHELL_ACCESS)

    def test_shell_status_sits_between_personality_files_and_identity(self) -> None:
        order = list(AgentStatus)
        self.assertEqual(
            order.index(AgentStatus.INSTALLING_APPLIED_SHELL),
            order.index(AgentStatus.INSTALLING_LINKED_AGENT_PERSONALITY_FILES) + 1,
        )
        self.assertEqual(
            [order[order.index(AgentStatus.INSTALLING_APPLIED_SHELL) + offset] for offset in range(4)],
            [AgentStatus.INSTALLING_APPLIED_SHELL, AgentStatus.INSTALLING_GRANTED_SHELL_ACCESS,
             AgentStatus.INSTALLING_APPLIED_PERSONALITY, AgentStatus.INSTALLING_APPLIED_TOOLS],
        )


class CleanupTests(unittest.TestCase):
    def cleanup(self, break_status: AgentStatus) -> tuple[AgentDTO, MagicMock]:
        calls = MagicMock()
        system, shell, runtime, data = MagicMock(), MagicMock(), MagicMock(), MagicMock()
        calls.attach_mock(shell.reset_shell, "reset_shell")
        calls.attach_mock(system.remove_agent_user, "remove_agent_user")
        service = RemovingService(MagicMock(), system, runtime, data, shell, MagicMock())
        agent = AgentDTO(status=AgentStatus.INSTALLING_INSTALLATION_ERROR, break_status=break_status, name="tester",
                         temp_path=Path("/tmp/x"), target_path=Path("/tmp/y"),
                         exceptions={"installation": RuntimeError("boom")})
        return service.cleanup(agent), calls

    def test_shell_is_reset_before_the_account_is_removed(self) -> None:
        result, calls = self.cleanup(AgentStatus.INSTALLING_APPLIED_PERSONALITY)
        self.assertEqual(result.status, AgentStatus.CLEANING_CLEANED)
        self.assertEqual([entry[0] for entry in calls.mock_calls], ["reset_shell", "remove_agent_user"])

    def test_no_shell_reset_when_the_step_did_not_run(self) -> None:
        _, calls = self.cleanup(AgentStatus.INSTALLING_LINKED_AGENT_PERSONALITY_FILES)
        self.assertEqual([entry[0] for entry in calls.mock_calls], ["remove_agent_user"])


class ShellServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.shells = Path(self.tmp.name) / "shells"
        self.shells.write_text(f"# comment\n{ROOT_SHELL}\n")
        self.service = ShellService(Configuration(), MagicMock(), shells_file=self.shells)
        self.account = next(account for account in pwd.getpwall() if account.pw_uid != 0)

    def test_valid_shell_runs_usermod(self) -> None:
        with patch.object(ShellService, "_run_command", return_value=True) as run:
            self.assertTrue(self.service.apply_shell(self.account.pw_name, ROOT_SHELL))
        run.assert_called_once_with(["usermod", "--shell", ROOT_SHELL, "--", self.account.pw_name])

    def test_rejected_shells(self) -> None:
        own_file = Path(self.tmp.name) / "mine"
        own_file.write_text("#!/bin/sh\n")
        own_file.chmod(0o755)
        self.shells.write_text(f"{ROOT_SHELL}\n{own_file}\n/bin/true\n")
        cases = {
            "relative": (ValueError, "bin/sh"),
            "missing": (FileNotFoundError, "/nonexistent/agents-shell"),
            "not listed": (PermissionError, "/bin/bash"),
            "directory": (PermissionError, "/bin"),
        }
        if os.getuid() != 0:
            cases["not owned by root"] = (PermissionError, str(own_file))
        for label, (error, shell) in cases.items():
            with self.subTest(label), patch.object(ShellService, "_run_command") as run:
                with self.assertRaises(error):
                    self.service.apply_shell(self.account.pw_name, shell)
                run.assert_not_called()

    def test_accounts_that_cannot_get_a_shell(self) -> None:
        for name, error in (("root", ValueError), ("-x", ValueError), ("no-such-agent-account", FileNotFoundError)):
            with self.subTest(name), patch.object(ShellService, "_run_command") as run:
                with self.assertRaises(error):
                    self.service.apply_shell(name, ROOT_SHELL)
                run.assert_not_called()

    def test_reset_gives_no_login_shell_and_ignores_missing_accounts(self) -> None:
        with patch.object(ShellService, "_run_command", return_value=True) as run:
            self.assertTrue(self.service.reset_shell("no-such-agent-account"))
            run.assert_not_called()
            self.service.reset_shell(self.account.pw_name)
        run.assert_called_once_with(["usermod", "--shell", self.service.no_login_shell(), "--", self.account.pw_name])

    def test_default_shell_comes_from_the_configuration(self) -> None:
        self.assertEqual(self.service.default_shell(), Configuration.AGENTS_SHELL_PATH)


class OnDemandUseCaseTests(unittest.TestCase):
    def agents_service(self, shell: ShellService, personality: PersonalityService) -> AgentsService:
        return AgentsService(MagicMock(), MagicMock(), MagicMock(), shell, personality, MagicMock(), MagicMock(),
                             ActivityService())

    def test_apply_shell_loads_the_installed_agent(self) -> None:
        shell = ShellService(Configuration(), app_data())
        with patch.object(ShellService, "apply_shell", return_value=True) as apply:
            result = self.agents_service(shell, MagicMock()).apply_shell("tester")
        apply.assert_called_once_with("tester", Configuration.AGENTS_SHELL_PATH)
        self.assertEqual(result["status"], "Shell was applied")
        self.assertEqual(result["details"]["status"], "configuring_applied_shell")

    def test_apply_shell_takes_it_away_without_the_grant(self) -> None:
        shell = ShellService(Configuration(), app_data({**AGENT_CONFIG, "shell_access": False}))
        with patch.object(ShellService, "apply_shell") as apply, \
                patch.object(ShellService, "reset_shell", return_value=True) as reset:
            result = self.agents_service(shell, MagicMock()).apply_shell("tester")
        reset.assert_called_once_with("tester")
        apply.assert_not_called()
        self.assertTrue(result["successful"])
        self.assertIs(result["details"]["shell_access"], False)

    def test_apply_shell_failure_is_reported(self) -> None:
        shell = ShellService(Configuration(), app_data())
        with patch.object(ShellService, "apply_shell", side_effect=PermissionError("not in /etc/shells")):
            result = self.agents_service(shell, MagicMock()).apply_shell("tester")
        self.assertEqual(result["status"], "Shell could not be applied")
        self.assertEqual(result["details"]["break_status"], "configuring_agent_created")
        self.assertIn("not in /etc/shells", result["details"]["exceptions"]["configuring"])

    def test_apply_personality_calls_the_runtime_port(self) -> None:
        runtime, system = MagicMock(), MagicMock()
        personality = PersonalityService(runtime, app_data(), system, Configuration())
        result = self.agents_service(MagicMock(), personality).apply_personality("tester")
        system.copy_agent_files.assert_called_once_with(
            Path("/var/lib/agents-system/agents/tester/personality"), "/home/tester", "md")
        runtime.apply_identity.assert_called_once_with("tester", "/home/tester")
        self.assertEqual(result["status"], "Personality was applied")

    def test_apply_personality_for_an_unknown_agent_fails(self) -> None:
        data = app_data()
        data.get_agents_path.side_effect = FileNotFoundError("no agent")
        result = self.agents_service(MagicMock(), PersonalityService(MagicMock(), data, MagicMock(), Configuration())).apply_personality("ghost")
        self.assertEqual(result["status"], "Personality could not be applied")
        self.assertEqual(result["details"]["break_status"], "configuring_initialized")


if __name__ == "__main__":
    unittest.main()
