from .removing_service import RemovingService
from .installer_service import InstallerService
from .running_service import RunningService
from .shell_service import ShellService
from .personality_service import PersonalityService
from .tools_service import ToolsService
from .login_service import LoginService
from .activity_service import ActivityService
from ..models import (
    AgentDTO,
    MessageResultDTO,
    MessageDTO,
    LoginResultDTO
    )
from ..enums import AgentStatus
from ..exceptions import AgentBusyError
from collections.abc import Callable
from contextlib import AbstractContextManager
import logging
from typing import Any

LOGGER = logging.getLogger(__name__)


class AgentsService:
    _removing_service: RemovingService
    _installer_service: InstallerService
    _running_service: RunningService
    _shell_service: ShellService
    _personality_service: PersonalityService
    _tools_service: ToolsService
    _login_service: LoginService
    _activity_service: ActivityService
    def __init__(self, 
                 installer_service: InstallerService, 
                 removing_service: RemovingService,
                 running_service: RunningService,
                 shell_service: ShellService,
                 personality_service: PersonalityService,
                 tools_service: ToolsService,
                 login_service: LoginService,
                 activity_service: ActivityService
                 ):
        self._removing_service = removing_service
        self._installer_service = installer_service
        self._running_service = running_service
        self._shell_service = shell_service
        self._personality_service = personality_service
        self._tools_service = tools_service
        self._login_service = login_service
        self._activity_service = activity_service

    _ANSWERS = {
        AgentStatus.INSTALLING_INSTALLED: "Agent was installed",
        AgentStatus.CLEANING_CLEANED: "Agent could not be installed, clean up success",
        AgentStatus.CLEANING_ERROR: "Agent could not be installed; clean up failed.",
        AgentStatus.REMOVING_REMOVED: "Agent was removed",
        AgentStatus.RUNNING_SUCCESS: "Agent was running",
        AgentStatus.CONFIGURING_APPLIED_SHELL: "Shell was applied",
        AgentStatus.CONFIGURING_APPLIED_PERSONALITY: "Personality was applied",
        AgentStatus.CONFIGURING_APPLIED_TOOLS: "Tools were applied",
        AgentStatus.LOGIN_WAITING: "Agent login waits for the code",
        AgentStatus.LOGIN_COMPLETED: "Agent is logged in",
        AgentStatus.LOGIN_CANCELLED: "Agent login was cancelled",
        AgentStatus.LOGIN_NOT_PENDING: "No agent login waits for a code",
        AgentStatus.LOGIN_CHECKED: "Agent login was checked",
    }

    # Answered, but the agent is not installed.
    _FAILURES = (AgentStatus.CLEANING_CLEANED, AgentStatus.CLEANING_ERROR)

    def _answer(self, result: AgentDTO | MessageResultDTO | LoginResultDTO, failure: str) -> dict[str, Any]:
        """successful: whether the requested thing was done, for the exit code of the command."""
        return {
            "status": self._ANSWERS.get(result.status, failure),
            "successful": result.status in self._ANSWERS and result.status not in self._FAILURES,
            "details": result.to_dict(),
        }

    def _admitted(self, admission: AbstractContextManager, name: str | None, work: Callable[[Any], dict[str, Any]]) -> dict[str, Any]:
        """Do the work while ActivityService keeps colliding work away; a refusal is an answer too."""
        try:
            with admission as claim:
                return work(claim)
        except AgentBusyError as busy:
            LOGGER.warning("Refused: %s", busy)
            details = {"status": AgentStatus.AGENT_BUSY.value, "name": name, "exceptions": {"activity": str(busy)}}
            return {"status": "Agent is busy", "successful": False, "details": details}

    def install_agent(self, path: str, force: bool, name: str | None = None) -> dict[str, Any]:
        def work(claim: Callable[[str], None]) -> dict[str, Any]:
            agent = self._installer_service.install(path, force, name, claim)
            if agent.status == AgentStatus.INSTALLING_INSTALLATION_ERROR:
                agent = self._removing_service.cleanup(agent)
            return self._answer(agent, "Agent could not be installed")
        return self._admitted(self._activity_service.change("instalacja"), name, work)

    def removing_agent(self, name: str) -> dict[str, Any]:
        def work(_claim: Callable[[str], None]) -> dict[str, Any]:
            self._login_service.forget(name)
            return self._answer(self._removing_service.remove(name), "Agent could not be removed")
        return self._admitted(self._activity_service.change("usuwanie", name), name, work)

    def run_agent(self, agent_name: str, message: str) -> dict[str, Any]:
        request = MessageDTO(status=AgentStatus.RUNNING_RUN_INITIALIED, message=message, name=agent_name)
        return self._admitted(self._activity_service.turn(agent_name), agent_name, lambda _: self._answer(
            self._running_service.run_agent(request), "Agent wasn't running"))

    def apply_shell(self, agent_name: str) -> dict[str, Any]:
        """Set the login shell config.json grants an installed agent, or take it away."""
        return self._configure("zmiana powłoki", agent_name, self._shell_service.configure, "Shell could not be applied")

    def apply_personality(self, agent_name: str) -> dict[str, Any]:
        """Apply the personality (identity) of an installed agent in the agent runtime."""
        return self._configure("zmiana osobowości", agent_name, self._personality_service.apply_personality,
                               "Personality could not be applied")

    def apply_tools(self, agent_name: str) -> dict[str, Any]:
        """Tool policy of an installed agent, with agents-shell (sudoers, MCP server) only if granted."""
        return self._configure("zmiana narzędzi", agent_name, self._tools_service.configure, "Tools could not be applied")

    def _configure(self, label: str, name: str, step: Callable[[str], AgentDTO], failure: str) -> dict[str, Any]:
        return self._admitted(self._activity_service.change(label, name), name, lambda _: self._answer(step(name), failure))

    def login_agent(self, agent_name: str, provider: str | None = None, cancel: bool = False) -> dict[str, Any]:
        """Start (or cancel) a device-code login of an installed agent to its model provider."""
        if cancel:
            return self._answer(self._login_service.cancel(agent_name), "Agent login failed")
        return self._admitted(self._activity_service.login(agent_name), agent_name, lambda _: self._answer(
            self._login_service.login(agent_name, provider), "Agent login failed"))

    def login_status(self, agent_name: str) -> dict[str, Any]:
        return self._answer(self._login_service.status(agent_name), "Agent login could not be checked")
