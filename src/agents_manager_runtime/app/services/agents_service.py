from .removing_service import RemovingService
from .installer_service import InstallerService
from .running_service import RunningService
from .shell_service import ShellService
from .personality_service import PersonalityService
from ..models import (
    AgentDTO,
    MessageResultDTO,
    MessageDTO
    )
from ..enums import AgentStatus
from typing import Any
class AgentsService:
    
    _removing_service: RemovingService
    _installer_service: InstallerService
    _running_service: RunningService
    _shell_service: ShellService
    _personality_service: PersonalityService
    def __init__(self, 
                 installer_service: InstallerService, 
                 removing_service: RemovingService,
                 running_service: RunningService,
                 shell_service: ShellService,
                 personality_service: PersonalityService
                 ):
        self._removing_service = removing_service
        self._installer_service = installer_service
        self._running_service = running_service
        self._shell_service = shell_service
        self._personality_service = personality_service



    def install_agent(self, path: str, force: bool) -> dict[str, Any]:
        agent: AgentDTO  = self._installer_service.install(path, force)
        if agent.status == AgentStatus.INSTALLING_INSTALLATION_ERROR:
            return self._cleanup(agent)
        elif agent.status == AgentStatus.INSTALLING_INSTALLED:
            return {
                "status": "Agent was installed",
                "details" :agent.to_dict()
            }
        else:
            return {
                "status" : "Agent could not be installed",
                "details" : agent.to_dict()
                } 
        
    def removing_agent(self, name: str) -> dict[str, Any]:
        agent_dto: AgentDTO = self._removing_service.remove(name)
        if agent_dto.status == AgentStatus.REMOVING_REMOVED:
            return {
                "status": "Agent was removed",
                "details": agent_dto.to_dict()
            }
        elif agent_dto.status == AgentStatus.REMVIGN_REMOVED_ERROR:
            return {
                    "status": "Agent could not be removed",
                    "details" :agent_dto.to_dict()
                }
        else:
            return {
                        "status" : "Agent could not be removed",
                        "details" : agent_dto.to_dict()
                    } 

    def run_agent(self, agent_name: str, message: str) -> dict[str, Any]:
        message_dto = MessageDTO(
            status=AgentStatus.RUNNING_RUN_INITIALIED,
            message=message,
            name=agent_name
        )
        result: MessageResultDTO = self._running_service.run_agent(message_dto)
        if result.status == AgentStatus.RUNNING_SUCCESS:
            return {
                "status": "Agent was running",
                "details" : result.to_dict()
            } 
        elif result.status == AgentStatus.RUNNING_FAILED:
            return {
                "status": "Agent wasn't running",
                "details" : result.to_dict()
            } 
        else:
            return {
                "status": "Unknown error",
                "details" : result.to_dict()
            } 

    def apply_shell(self, agent_name: str) -> dict[str, Any]:
        """Set the login shell of an installed agent (agents-shell unless config.json names one)."""
        agent_dto: AgentDTO = self._shell_service.configure(agent_name)
        if agent_dto.status == AgentStatus.CONFIGURING_APPLIED_SHELL:
            return {
                "status": "Shell was applied",
                "details": agent_dto.to_dict()
            }
        return {
            "status": "Shell could not be applied",
            "details": agent_dto.to_dict()
        }

    def apply_personality(self, agent_name: str) -> dict[str, Any]:
        """Apply the personality (identity) of an installed agent in the agent runtime."""
        agent_dto: AgentDTO = self._personality_service.apply_personality(agent_name)
        if agent_dto.status == AgentStatus.CONFIGURING_APPLIED_PERSONALITY:
            return {
                "status": "Personality was applied",
                "details": agent_dto.to_dict()
            }
        return {
            "status": "Personality could not be applied",
            "details": agent_dto.to_dict()
        }

    def _cleanup(self, agent: AgentDTO) -> dict[str, Any]:
        agent_dto: AgentDTO  = self._removing_service.cleanup(agent)
        if agent_dto.status == AgentStatus.CLEANING_ERROR:
            return {
                        "status": "Agent could not be installed; clean up failed.",
                        "details": agent_dto.to_dict()
                    }
        elif agent_dto.status == AgentStatus.CLEANING_CLEANED:
            return {
                            "status": "Agent could not be installed, clean up success",
                            "details" :agent_dto.to_dict()
                }
        else:
            return {
                        "status" : " could not be installed; clran up failed.",
                        "details" : "Unknown error"
                    } 