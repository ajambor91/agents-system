"""Agent turns reach agents-shell only through the MCP adapter: sudoers access, MCP server, tool policy."""
from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
import stat
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, call, patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager_runtime.app.adapters.open_claw_runtime import OpenClawRuntime
from agents_manager_runtime.app.agent import AgentOpenclaw
from agents_manager_runtime.app.enums import AgentStatus
from agents_manager_runtime.app.exceptions import CommandExecutionError
from agents_manager_runtime.app.models import AgentDTO
from agents_manager_runtime.app.open_claw import OpenClawFacade
from agents_manager_runtime.app.services import ActivityService, AgentsService, RemovingService, ShellService, ToolsService

ADAPTER = "/bin/sh"  # root-owned and not writable by others on every host; stands in for agents-shell-mcp


class Configuration:
    AGENTS_SHELL_PATH = "/usr/local/bin/agents-shell"
    AGENTS_SHELL_MCP_PATH = ADAPTER


def agent(tools: dict | None = None, **fields):
    """An agent with agents-shell granted; shell_access=False (or None: no such field) takes it away."""
    config = {"schema_version": 1, "kind": "agent-config", "name": "tester", "user": "tester", "model": "m",
              "shell_access": True, **fields}
    if config["shell_access"] is None:
        del config["shell_access"]
    if tools is not None:
        config["tools"] = tools
    return AgentOpenclaw.create("/var/lib/agents-system/tester", config)


def other_accounts() -> tuple[str, str]:
    """Two distinct non-root accounts of this host: a gateway and an agent."""
    names = [account.pw_name for account in pwd.getpwall()
             if account.pw_uid != 0 and ShellService.ACCOUNT_NAME.fullmatch(account.pw_name)]
    return names[0], names[1]


class PolicyTests(unittest.TestCase):
    def test_shell_exec_is_allowed_and_exec_denied_whatever_the_config_says(self) -> None:
        policy = ToolsService.policy(agent({"profile": "coding", "deny": ["exec", "process"]}))
        self.assertEqual(policy, {"profile": "coding", "allow": ["agents-shell-tester__shell_exec"],
                                  "deny": ["exec", "process"]})
        self.assertEqual(ToolsService.policy(agent())["deny"], ["exec", "process"])

    def test_config_allow_and_also_allow_are_merged_into_one_finite_list(self) -> None:
        policy = ToolsService.policy(agent({"allow": ["web_search"], "alsoAllow": ["memory_get"], "deny": ["browser"],
                                            "also_allow": ["agent_exec"]}))
        self.assertEqual(policy["allow"], ["web_search", "memory_get", "agents-shell-tester__shell_exec"])
        self.assertEqual(policy["deny"], ["browser", "exec", "process"])
        self.assertNotIn("alsoAllow", policy)
        self.assertNotIn("also_allow", policy)

    def test_malformed_lists_are_rejected(self) -> None:
        for tools in ({"allow": "exec"}, {"deny": [1]}, {"alsoAllow": [""]}):
            with self.subTest(tools), self.assertRaises(ValueError):
                ToolsService.policy(agent(tools))

    def test_server_runs_the_adapter_as_the_agent_for_this_agent_only(self) -> None:
        service = ToolsService(MagicMock(), ShellService(Configuration(), MagicMock()), MagicMock())
        self.assertEqual(service.server("tester"), {
            "command": "/usr/bin/sudo", "args": ["-n", "-u", "tester", "--", ADAPTER],
            "codex": {"agents": ["tester"], "defaultToolsApprovalMode": "approve"},
        })

    def test_apply_registers_server_and_policy_through_the_port(self) -> None:
        runtime = MagicMock()
        ToolsService(runtime, ShellService(Configuration(), MagicMock()), MagicMock()).apply(agent())
        name, server_name, server, policy = runtime.apply_tools.call_args.args
        self.assertEqual((name, server_name), ("tester", "agents-shell-tester"))
        self.assertEqual(server["args"][2], "tester")
        self.assertIn("agents-shell-tester__shell_exec", policy["allow"])


class WithoutShellTests(unittest.TestCase):
    """The shell is a conscious grant: an agent without it runs no commands at all."""

    def test_no_field_means_no_shell(self) -> None:
        self.assertFalse(agent(shell_access=None).has_shell_access())
        self.assertFalse(agent(shell_access=False).has_shell_access())
        self.assertTrue(agent().has_shell_access())

    def test_only_a_json_boolean_grants_it(self) -> None:
        for value in ("true", "false", 1, 0, [], {}):
            with self.subTest(value), self.assertRaises(ValueError):
                agent(shell_access=value)

    def test_policy_has_no_way_to_a_command(self) -> None:
        policy = ToolsService.policy(agent({"profile": "coding"}, shell_access=None))
        self.assertEqual(policy["allow"], ["session_status"], "empty would mean: everything is allowed")
        for tool in ("exec", "process", "group:runtime", "group:fs", "group:automation", "group:nodes", "terminal",
                     "sessions_send", "sessions_spawn", "agents-shell-*"):
            self.assertIn(tool, policy["deny"])

    def test_config_keeps_its_harmless_tools_but_cannot_grant_the_shell(self) -> None:
        policy = ToolsService.policy(agent({"allow": ["web_search", "exec", "agents-shell-other__shell_exec"],
                                            "deny": ["browser"]}, shell_access=False))
        self.assertIn("web_search", policy["allow"])
        self.assertNotIn("agents-shell-tester__shell_exec", policy["allow"])
        self.assertEqual(policy["deny"][0], "browser")
        self.assertLessEqual({"exec", "agents-shell-*"}, set(policy["deny"]), "OpenClaw: deny wins over allow")

    def test_a_wildcard_would_turn_the_native_shell_on_so_it_is_refused(self) -> None:
        for granted in (True, False):
            for key in ("allow", "alsoAllow"):
                with self.subTest((granted, key)), self.assertRaisesRegex(ValueError, r"\*"):
                    ToolsService.policy(agent({key: ["web_search", "*"]}, shell_access=granted))

    def test_apply_sets_the_policy_then_removes_the_server(self) -> None:
        runtime = MagicMock()
        ToolsService(runtime, ShellService(Configuration(), MagicMock()), MagicMock()).apply(agent(shell_access=False))
        self.assertEqual([entry[0] for entry in runtime.mock_calls], ["apply_tools_policy", "remove_tools"])
        name, policy = runtime.apply_tools_policy.call_args.args
        self.assertEqual((name, policy["allow"]), ("tester", ["session_status"]))
        runtime.remove_tools.assert_called_once_with("agents-shell-tester")

    def test_shell_service_takes_both_accesses_away(self) -> None:
        with tempfile.TemporaryDirectory() as sudoers:
            service = ShellService(Configuration(), MagicMock(), sudoers_dir=Path(sudoers))
            rule = Path(sudoers) / "agents-system-tester"
            rule.write_text("left by an earlier installation")
            refused = agent(shell="/bin/bash", shell_access=False)
            with patch.object(ShellService, "grant_shell_access") as grant, \
                    patch.object(ShellService, "apply_shell") as apply, \
                    patch.object(ShellService, "reset_shell", return_value=True) as reset:
                self.assertTrue(service.set_shell_access(refused, "gateway"))
                self.assertTrue(service.set_login_shell(refused))
            self.assertFalse(rule.exists())
            grant.assert_not_called()
            apply.assert_not_called()
            reset.assert_called_once_with("tester")
            self.assertEqual(service.shell_for(refused), service.no_login_shell())

    def test_adapter_reaches_the_policy_alone(self) -> None:
        with patch("agents_manager_runtime.app.adapters.open_claw_runtime.OpenClawFacade") as facade:
            OpenClawRuntime(Configuration()).apply_tools_policy("tester", {"allow": ["session_status"]})
        facade.return_value.set_agent_tools.assert_called_once_with("tester", {"allow": ["session_status"]})
        facade.return_value.set_mcp_server.assert_not_called()

    def test_agents_of_the_repository(self) -> None:
        granted = set()
        for path in sorted((SRC.parent / "agents").glob("*/config.json")):
            definition = AgentOpenclaw.create(str(path.parent), json.loads(path.read_text(encoding="utf-8")))
            ToolsService.policy(definition)
            if definition.has_shell_access():
                granted.add(definition.get_agent_name())
        self.assertEqual(granted, {"mimir"}, "a new grant is a decision: write it here too")


class ShellAccessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sudoers = Path(self.tmp.name)
        self.service = ShellService(Configuration(), MagicMock(), sudoers_dir=self.sudoers)
        self.gateway, self.agent = other_accounts()

    def test_rule_lets_the_gateway_start_only_the_adapter_as_the_agent(self) -> None:
        checked = []

        def visudo(command):
            path = Path(command[-1])
            checked.append((command[:-1], path.name.startswith("."), stat.S_IMODE(path.stat().st_mode)))
            return True

        with patch.object(ShellService, "_run_command", side_effect=visudo):
            self.assertTrue(self.service.grant_shell_access(self.agent, self.gateway))
        self.assertEqual(checked, [(["visudo", "-c", "-q", "-f"], True, 0o440)])
        rule = (self.sudoers / f"agents-system-{self.agent}").read_text()
        self.assertIn(f'{self.gateway} ALL=({self.agent}) NOPASSWD: {ADAPTER} ""\n', rule)
        self.assertEqual([path.name for path in self.sudoers.iterdir()], [f"agents-system-{self.agent}"])

    def test_a_rule_visudo_rejects_is_never_installed(self) -> None:
        failure = CommandExecutionError(__import__("subprocess").CalledProcessError(1, ["visudo"]))
        with patch.object(ShellService, "_run_command", side_effect=failure), self.assertRaises(CommandExecutionError):
            self.service.grant_shell_access(self.agent, self.gateway)
        self.assertEqual(list(self.sudoers.iterdir()), [])

    def test_refused_accounts(self) -> None:
        for agent_name, gateway in (("root", self.gateway), (self.agent, "root"), (self.agent, self.agent),
                                    ("a.b", self.gateway), (self.agent, "-x"), ("no-such-agent-account", self.gateway)):
            with self.subTest((agent_name, gateway)), patch.object(ShellService, "_run_command") as run:
                with self.assertRaises((ValueError, FileNotFoundError)):
                    self.service.grant_shell_access(agent_name, gateway)
                run.assert_not_called()

    def test_adapter_must_be_root_owned(self) -> None:
        if os.getuid() == 0:
            self.skipTest("every file is root-owned for root")
        own = Path(self.tmp.name) / "adapter"
        own.write_text("#!/bin/sh\n")
        own.chmod(0o755)
        with patch.object(Configuration, "AGENTS_SHELL_MCP_PATH", str(own)), self.assertRaises(PermissionError):
            self.service.grant_shell_access(self.agent, self.gateway)

    def test_revoke_is_idempotent(self) -> None:
        rule = self.sudoers / f"agents-system-{self.agent}"
        rule.write_text("x")
        self.assertTrue(self.service.revoke_shell_access(self.agent))
        self.assertFalse(rule.exists())
        self.assertTrue(self.service.revoke_shell_access(self.agent))


class FacadeTests(unittest.TestCase):
    def facade(self, side_effect=None) -> OpenClawFacade:
        facade = OpenClawFacade()
        facade._run_as_user = MagicMock(side_effect=side_effect, return_value=MagicMock(stdout=""))
        return facade

    def test_commands(self) -> None:
        facade = self.facade()
        facade.set_mcp_server("agents-shell-tester", {"command": "/usr/bin/sudo", "args": ["-n"]})
        facade.set_agent_tools("tester", {"allow": ["agents-shell-tester__shell_exec"]})
        facade.unset_mcp_server("agents-shell-tester")
        self.assertEqual(facade._run_as_user.call_args_list, [
            call(["openclaw", "mcp", "set", "agents-shell-tester", '{"command":"/usr/bin/sudo","args":["-n"]}']),
            call(["openclaw", "config", "set", "agents.entries.tester.tools",
                  '{"allow":["agents-shell-tester__shell_exec"]}', "--strict-json"]),
            call(["openclaw", "mcp", "unset", "agents-shell-tester"]),
        ])

    def test_unset_of_a_missing_server_succeeds_other_errors_raise(self) -> None:
        missing = RuntimeError({"err": "", "out": 'No MCP server named "agents-shell-tester" in config.', "det": "1"})
        self.assertTrue(self.facade(missing).unset_mcp_server("agents-shell-tester"))
        broken = RuntimeError({"err": "config is invalid", "out": "", "det": "1"})
        with self.assertRaises(RuntimeError):
            self.facade(broken).unset_mcp_server("agents-shell-tester")

    def test_gateway_user(self) -> None:
        self.assertEqual(OpenClawFacade().gateway_user(), "adam")


class RemovalTests(unittest.TestCase):
    def services(self):
        calls = MagicMock()
        system, runtime, data, shell, tools = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        for name, mock in (("remove_tools", tools.remove), ("revoke_shell_access", shell.revoke_shell_access),
                           ("reset_shell", shell.reset_shell), ("remove_agent_user", system.remove_agent_user),
                           ("remove_agent", runtime.remove_agent)):
            calls.attach_mock(mock, name)
        return RemovingService(MagicMock(), system, runtime, data, shell, tools), calls

    def test_cleanup_takes_tools_and_access_away_before_the_account(self) -> None:
        service, calls = self.services()
        agent_dto = AgentDTO(status=AgentStatus.INSTALLING_INSTALLATION_ERROR,
                             break_status=AgentStatus.INSTALLING_APPLIED_TOOLS, name="tester",
                             temp_path=Path("/tmp/t"), target_path=Path("/tmp/d"),
                             exceptions={"installation": RuntimeError("boom")})
        self.assertEqual(service.cleanup(agent_dto).status, AgentStatus.CLEANING_CLEANED)
        self.assertEqual([entry[0] for entry in calls.mock_calls],
                         ["remove_tools", "revoke_shell_access", "reset_shell", "remove_agent_user", "remove_agent"])

    def test_no_access_to_revoke_before_it_was_granted(self) -> None:
        service, calls = self.services()
        agent_dto = AgentDTO(status=AgentStatus.INSTALLING_INSTALLATION_ERROR,
                             break_status=AgentStatus.INSTALLING_APPLIED_SHELL, name="tester",
                             exceptions={"installation": RuntimeError("boom")})
        service.cleanup(agent_dto)
        names = [entry[0] for entry in calls.mock_calls]
        self.assertNotIn("remove_tools", names)
        self.assertNotIn("revoke_shell_access", names)

    def test_remove_takes_tools_and_access_away_first(self) -> None:
        service, calls = self.services()
        service._app_data_service.get_agent_data.return_value = {
            "schema_version": 1, "kind": "agent-config", "name": "tester", "user": "tester", "model": "m"}
        result = service.remove("tester")
        self.assertEqual(result.status, AgentStatus.REMOVING_REMOVED, result.exceptions)
        self.assertEqual([entry[0] for entry in calls.mock_calls][:4],
                         ["remove_tools", "revoke_shell_access", "remove_agent_user", "remove_agent"])


class ApplyToolsUseCaseTests(unittest.TestCase):
    def data(self, shell_access: bool = True) -> MagicMock:
        data = MagicMock()
        data.get_agents_path.return_value = "/var/lib/agents-system/tester"
        data.get_agent_data.return_value = {"schema_version": 1, "kind": "agent-config", "name": "tester",
                                            "user": "tester", "model": "m", "tools": {"deny": ["exec"]},
                                            "shell_access": shell_access}
        return data

    def test_grants_access_then_applies_tools(self) -> None:
        runtime, shell = MagicMock(), MagicMock(spec=ShellService)
        runtime.gateway_user.return_value = "gateway"
        shell.mcp_adapter.return_value = ADAPTER
        calls = MagicMock()
        calls.attach_mock(shell.set_shell_access, "set_shell_access")
        calls.attach_mock(runtime.apply_tools, "apply_tools")
        tools = ToolsService(runtime, shell, self.data())
        result = AgentsService(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), tools, MagicMock(),
                               ActivityService()).apply_tools("tester")
        self.assertEqual(result["status"], "Tools were applied")
        self.assertEqual(result["details"]["status"], "configuring_applied_tools")
        self.assertIs(result["details"]["shell_access"], True)
        self.assertEqual([entry[0] for entry in calls.mock_calls], ["set_shell_access", "apply_tools"])
        granted, gateway = calls.mock_calls[0].args
        self.assertEqual((granted.get_agent_name(), gateway), ("tester", "gateway"))

    def test_without_the_grant_it_takes_the_shell_away(self) -> None:
        runtime, shell = MagicMock(), MagicMock(spec=ShellService)
        tools = ToolsService(runtime, shell, self.data(shell_access=False))
        result = AgentsService(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), tools, MagicMock(),
                               ActivityService()).apply_tools("tester")
        self.assertTrue(result["successful"], result)
        self.assertIs(result["details"]["shell_access"], False)
        self.assertFalse(shell.set_shell_access.call_args.args[0].has_shell_access())
        runtime.apply_tools.assert_not_called()
        runtime.remove_tools.assert_called_once_with("agents-shell-tester")

    def test_failed_access_stops_before_the_tools(self) -> None:
        runtime, shell = MagicMock(), MagicMock(spec=ShellService)
        shell.set_shell_access.side_effect = PermissionError("adapter not root-owned")
        tools = ToolsService(runtime, shell, self.data())
        result = AgentsService(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), tools, MagicMock(),
                               ActivityService()).apply_tools("tester")
        self.assertEqual(result["status"], "Tools could not be applied")
        self.assertEqual(result["details"]["break_status"], "configuring_agent_created")
        runtime.apply_tools.assert_not_called()
        json.dumps(result["details"])


if __name__ == "__main__":
    unittest.main()
