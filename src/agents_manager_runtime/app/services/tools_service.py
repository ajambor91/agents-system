"""Tools of an agent in the agent runtime: agents-shell, when granted, is its only way to run commands."""
from __future__ import annotations

import logging
from typing import Any

from .app_data_service import AppDataService
from .shell_service import ShellService
from ..agent import Agent, AgentOpenclaw
from ..enums import AgentStatus
from ..models import AgentDTO
from ..ports import AgentRuntimeTools

LOGGER = logging.getLogger(__name__)


class ToolsService:
    """Register the agent's agents-shell MCP server and its tool policy.

    Commands need a grant: "shell_access": true in the agent's config.json.
    Without it there is no MCP server and no sudoers rule, and the policy denies
    every tool that runs commands or writes files as the gateway account.

    With the grant, the MCP server runs the agents-shell MCP adapter as the agent account
    (`sudo -n -u <agent>`, allowed by ShellService.grant_shell_access); its one
    tool, shell_exec, goes to the agents_shell runtime, which runs the command
    as that account under CommandPolicy. The tool policy from config.json is
    made finite: shell_exec is always allowed, exec and process always denied.
    A finite allow list also turns off the agent runtime's native shell and
    file tools (Codex), so shell_exec is the only way to run commands. An empty
    or wildcard allow list would leave them on, so neither is ever written.
    """

    SERVER_PREFIX = "agents-shell-"
    TOOL_NAME = "shell_exec"
    SUDO = "/usr/bin/sudo"
    ALWAYS_DENIED = ("exec", "process")
    # Without the grant, whatever config.json allows: commands, files (written as the gateway account
    # they become commands), scheduled jobs, terminals and nodes, agents-shell of another agent,
    # and sessions of another agent, which may have the grant.
    DENIED_WITHOUT_SHELL = ("group:runtime", "group:fs", "group:automation", "group:nodes", "terminal",
                            "sessions_send", "sessions_spawn", "subagents", "conversations_send",
                            "conversations_turn", f"{SERVER_PREFIX}*")
    # Keeps the allow list of an agent without tools finite: it only reads the status of its session.
    HARMLESS_TOOL = "session_status"

    _agents_runtime: AgentRuntimeTools
    _shell_service: ShellService
    _app_data_service: AppDataService

    def __init__(self, agents_runtime: AgentRuntimeTools, shell_service: ShellService, app_data: AppDataService):
        self._agents_runtime = agents_runtime
        self._shell_service = shell_service
        self._app_data_service = app_data

    @classmethod
    def server_name(cls, agent_name: str) -> str:
        return f"{cls.SERVER_PREFIX}{agent_name}"

    @classmethod
    def tool_name(cls, agent_name: str) -> str:
        """The name the agent runtime gives the tool: <server>__<tool>."""
        return f"{cls.server_name(agent_name)}__{cls.TOOL_NAME}"

    def server(self, agent_name: str) -> dict[str, Any]:
        return {
            "command": self.SUDO,
            "args": ["-n", "-u", agent_name, "--", self._shell_service.mcp_adapter()],
            # Codex app-server: only this agent gets the server, calls need no operator approval.
            "codex": {"agents": [agent_name], "defaultToolsApprovalMode": "approve"},
        }

    @classmethod
    def policy(cls, agent: Agent) -> dict[str, Any]:
        tools = agent.get_agent_tools()
        allowed = [*cls._names(tools.pop("allow", None)), *cls._names(tools.pop("alsoAllow", None))]
        denied = cls._names(tools.pop("deny", None))
        tools.pop("also_allow", None)
        wildcards = [name for name in allowed if "*" in name]
        if wildcards:
            raise ValueError(f"tools.allow must name the tools, without wildcards: {', '.join(wildcards)}")
        if agent.has_shell_access():
            allowed.append(cls.tool_name(agent.get_agent_name()))
        else:
            allowed.append(cls.HARMLESS_TOOL)
            denied.extend(cls.DENIED_WITHOUT_SHELL)
        return {
            **tools,
            "allow": list(dict.fromkeys(allowed)),
            "deny": list(dict.fromkeys([*denied, *cls.ALWAYS_DENIED])),
        }

    def apply(self, agent: Agent) -> bool:
        name = agent.get_agent_name()
        if not agent.has_shell_access():
            LOGGER.info("Applying tools without shell access: agent=%s", name)
            self._agents_runtime.apply_tools_policy(name, self.policy(agent))
            return self.remove(name)
        LOGGER.info("Applying tools: agent=%s server=%s", name, self.server_name(name))
        return self._agents_runtime.apply_tools(name, self.server_name(name), self.server(name), self.policy(agent))

    def remove(self, agent_name: str) -> bool:
        return self._agents_runtime.remove_tools(self.server_name(agent_name))

    def gateway_user(self) -> str:
        return self._agents_runtime.gateway_user()

    def configure(self, name: str) -> AgentDTO:
        """Use case: shell access and tools for an installed agent, on demand."""
        status = AgentStatus.CONFIGURING_INITIALIZED
        agent: Agent | None = None
        try:
            agent_path = self._app_data_service.get_agents_path(name)
            status = AgentStatus.CONFIGURING_GET_AGENT_PATH
            agent_config = self._app_data_service.get_agent_data(agent_path)
            status = AgentStatus.CONFIGURING_GET_AGENT_DATA
            agent = AgentOpenclaw.create(agent_path, agent_config)
            agent.update_status(AgentStatus.CONFIGURING_AGENT_CREATED)
            self._shell_service.set_shell_access(agent, self.gateway_user())
            agent.update_status(AgentStatus.CONFIGURING_GRANTED_SHELL_ACCESS)
            self.apply(agent)
            agent.update_status(AgentStatus.CONFIGURING_APPLIED_TOOLS)
            return AgentDTO(status=AgentStatus.CONFIGURING_APPLIED_TOOLS, name=agent.get_agent_name(),
                            group=agent.get_agent_group(), shell_access=agent.has_shell_access())
        except Exception as e:
            if isinstance(agent, Agent):
                status = agent.get_status() or status
            return AgentDTO(status=AgentStatus.CONFIGURING_FAILED, break_status=status,
                            name=agent.get_agent_name() if isinstance(agent, Agent) else name,
                            exceptions={'configuring': e})

    @staticmethod
    def _names(value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
            raise ValueError("tools.allow, tools.alsoAllow and tools.deny must be lists of names")
        return list(value)
