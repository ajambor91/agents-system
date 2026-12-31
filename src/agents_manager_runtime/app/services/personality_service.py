"""Use case: apply an installed agent's personality: its files in the home and its identity."""
from __future__ import annotations

from pathlib import Path

from lib.configuration import Configuration

from .app_data_service import AppDataService
from .system_service import SystemService
from ..agent import Agent, AgentOpenclaw
from ..enums import AgentStatus
from ..models import AgentDTO
from ..ports import AgentRuntimeApplyPersonality


class PersonalityService:
    _agents_runtime: AgentRuntimeApplyPersonality
    _app_data_service: AppDataService
    _system_service: SystemService
    _configuration: Configuration

    def __init__(self, agents_runtime: AgentRuntimeApplyPersonality, app_data: AppDataService,
                 system_service: SystemService, configuration: Configuration):
        self._agents_runtime = agents_runtime
        self._app_data_service = app_data
        self._system_service = system_service
        self._configuration = configuration

    def apply_personality(self, name: str) -> AgentDTO:
        status = AgentStatus.CONFIGURING_INITIALIZED
        agent: Agent | None = None
        try:
            agent_path = self._app_data_service.get_agents_path(name)
            status = AgentStatus.CONFIGURING_GET_AGENT_PATH
            agent_config = self._app_data_service.get_agent_data(agent_path)
            status = AgentStatus.CONFIGURING_GET_AGENT_DATA
            agent = AgentOpenclaw.create(agent_path, agent_config)
            agent.update_status(AgentStatus.CONFIGURING_AGENT_CREATED)
            self._system_service.protect_home(agent.get_agent_home(), agent.get_agent_name())
            self._system_service.copy_agent_files(
                Path(agent_path) / type(self._configuration).AGENT_PERSONALITY_DIR_NAME, agent.get_agent_home(), "md")
            self._agents_runtime.apply_identity(agent.get_agent_name(), agent.get_agent_home())
            agent.update_status(AgentStatus.CONFIGURING_APPLIED_PERSONALITY)
            return AgentDTO(status=AgentStatus.CONFIGURING_APPLIED_PERSONALITY, name=agent.get_agent_name(),
                            group=agent.get_agent_group())
        except Exception as e:
            if isinstance(agent, Agent):
                status = agent.get_status() or status
            return AgentDTO(status=AgentStatus.CONFIGURING_FAILED, break_status=status,
                            name=agent.get_agent_name() if isinstance(agent, Agent) else name,
                            exceptions={'configuring': e})
