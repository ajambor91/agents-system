from .system_service import SystemService
from .temp_files_service import TempFilesService
from .app_data_service import AppDataService
from .shell_service import ShellService
from ..agent import AgentOpenclaw, Agent
from ..ports import AgentRuntimeRemove
from ..enums import AgentStatus
from ..models import AgentDTO
import logging

LOGGER = logging.getLogger(__name__)


class RemovingService:
    _temp_service: TempFilesService
    _system_service: SystemService
    _agents_runtime: AgentRuntimeRemove
    _app_data_service: AppDataService
    _shell_service: ShellService

    def __init__(self, temp_service: TempFilesService, system_service: SystemService, agent_runtime: AgentRuntimeRemove, app_data: AppDataService, shell_service: ShellService):
        self._temp_service = temp_service
        self._shell_service = shell_service
        self._system_service = system_service
        self._agents_runtime = agent_runtime
        self._app_data_service = app_data

    def remove(self, name: str) -> AgentDTO:
        agent: Agent = None
        status = AgentStatus.REMOVING_INITIALIZED
        try:
            agent_path = self._app_data_service.get_agents_path(name)
            
            status = AgentStatus.REMOVING_GET_AGENT_PATH
            agent_config = self._app_data_service.get_agent_data(agent_path)
            status = AgentStatus.REMOVING_GET_AGENT_DATA
            agent = AgentOpenclaw.create(agent_path, agent_config)
            temp_path = self._temp_service.get_temp_path(agent.get_agent_name())
            source_path = self._app_data_service.get_source_path(agent_path)
            agent.update_agents_paths(agent_temp_path=temp_path, agent_source_path=source_path)
            agent.update_status(AgentStatus.REMOVING_CREATED)
            self._system_service.remove_agent_user(agent.get_agent_name())
            agent.update_status(AgentStatus.REMOVING_REMOVE_USER)
            self._agents_runtime.remove_agent(agent.get_agent_name())
            agent.update_status(AgentStatus.REMOVING_REMOVE_AGENT)
            self._app_data_service.remove_data(agent.get_agent_source_dir_path())
            agent.update_status(AgentStatus.REMOVING_REMOVE_TARGET)
            self._app_data_service.remove_data(agent.get_agent_temp_path())
            agent.update_status(AgentStatus.REMOVING_REMOVE_TEMP)
            self._app_data_service.remove_agent_data(agent.get_agent_name())
            agent.update_status(AgentStatus.REMOVING_REMOVE_ENTRY)
            return AgentDTO(
                status=AgentStatus.REMOVING_REMOVED,
                name=agent.get_agent_name(),
                home=agent.get_home_path(),
                group=agent.get_agent_group(),
                shell=agent.get_agent_shell(),
                source_dir_path=agent.get_agent_source_dir_path(),
                temp_path=agent.get_agent_temp_path(),
                target_path=agent.get_agent_target_path(),
                exceptions=None
                )
        except Exception as e:

            if isinstance(agent,Agent):
                status = agent.get_status() if agent.get_status() else status
                return AgentDTO(
                    status=AgentStatus.REMVIGN_REMOVED_ERROR,
                    break_status=status,
                    name=agent.get_agent_name(),
                    home=agent.get_home_path(),
                    group=agent.get_agent_group(),
                    shell=agent.get_agent_shell(),
                    source_dir_path=agent.get_agent_source_dir_path(),
                    temp_path=agent.get_agent_temp_path(),
                    target_path=agent.get_agent_target_path(),
                    exceptions= {'removing': e}
                )
            return AgentDTO(
                    status=AgentStatus.REMVIGN_REMOVED_ERROR,
                    break_status=status,
                    exceptions= {'removing': e}
                )

    def cleanup(self, agent: AgentDTO) -> AgentDTO:
        status = AgentStatus.CLEANING_INITIALIZED
        cleaning = self._check_is_cleaning_needed(agent)
        try:
            if not cleaning:
                return self._return_without_cleaning(agent)
            return self._cleaning(agent)
            
        except Exception as e:
            return AgentDTO(
                    status=AgentStatus.CLEANING_ERROR,
                    break_status=agent.break_status,
                    clean_status=agent.clean_status if agent.clean_status else status,
                    name=agent.name,
                    home=agent.home,
                    group=agent.group,
                    shell=agent.shell,
                    source_dir_path=agent.source_dir_path,
                    temp_path=agent.temp_path,
                    target_path=agent.target_path,
                    exceptions={'installation': agent.exceptions['installation'], 'cleaning': e}
                )


    def _cleaning(self, agent: AgentDTO) -> AgentDTO:
        """Undo every finished step, newest first; a failing step does not stop the rest."""
        statuses: list[AgentStatus] = list(AgentStatus)
        statuses.reverse()
        status_index = statuses.index(agent.break_status)
        steps_to_clean: list[AgentStatus] = self._runtime_after_account(statuses[status_index:])
        LOGGER.debug("Cleaning agent=%s break_status=%s steps=%s", agent.name, agent.break_status, steps_to_clean)
        errors: dict[str, Exception] = {}
        for status in steps_to_clean:
            undo = self._undo_step(agent, status)
            if undo is None:
                continue
            try:
                undo()
            except Exception as e:
                LOGGER.error("Cleaning step %s of agent %s failed: %s", status.value, agent.name, e)
                errors[f"cleaning:{status.value}"] = e
        clean_status = AgentStatus.CLEANING_ERROR if errors else AgentStatus.CLEANING_CLEANED
        return AgentDTO(
            status=clean_status,
            break_status=agent.break_status,
            clean_status=clean_status,
            name=agent.name,
            home=agent.home,
            group=agent.group,
            shell=agent.shell,
            source_dir_path=agent.source_dir_path,
            temp_path=agent.temp_path,
            target_path=agent.target_path,
            moved_aside=agent.moved_aside,
            exceptions={
                'installation': agent.exceptions['installation'],
                **errors,
            }
        )

    @staticmethod
    def _runtime_after_account(steps: list[AgentStatus]) -> list[AgentStatus]:
        """Remove the runtime agent only after the account (and its home) is gone.

        OpenClaw moves the agent workspace, which is the agent home, to the
        gateway user's Trash. The home belongs to the agent account under the
        root-owned /home, so the move fails and OpenClaw keeps the deletion
        pending, which blocks the next `agents add`. After `userdel -r` the
        workspace is missing and OpenClaw completes the deletion.
        """
        runtime, account = AgentStatus.INSTALLING_AGENBT_RUNTIME_INSTALLED, AgentStatus.INSTALLING_USER_CREATED
        if runtime not in steps or account not in steps:
            return steps
        ordered = [step for step in steps if step is not runtime]
        ordered.insert(ordered.index(account) + 1, runtime)
        return ordered

    def _undo_step(self, agent: AgentDTO, status: AgentStatus):
        """The action that undoes one installation step, or None when it left nothing."""
        match status:
            case AgentStatus.INSTALLING_APPLIED_SHELL:
                # Before the account is removed: if userdel fails, it cannot log in.
                return lambda: self._shell_service.reset_shell(agent.name)
            case AgentStatus.INSTALLING_CREATED_TEMP_DIR:
                return lambda: self._app_data_service.remove_data(agent.temp_path)
            case AgentStatus.INSTALLING_CREATED_TARGET_DIR:
                return lambda: self._app_data_service.remove_data(agent.target_path)
            case AgentStatus.INSTALLING_USER_CREATED:
                return lambda: self._system_service.remove_agent_user(agent.name)
            case AgentStatus.INSTALLING_AGENBT_RUNTIME_INSTALLED:
                return lambda: self._agents_runtime.remove_agent(agent.name)
            case AgentStatus.INSTALLING_INITIALIZED:
                return lambda: self._app_data_service.clean_agent_data(agent.name)
        return None

    def _return_without_cleaning(self, agent) -> AgentDTO:
         return AgentDTO(
                status=AgentStatus.CLEANING_CLEANED,
                break_status=agent.break_status,
                clean_status=AgentStatus.CLEANING_NO_NEEDED,
                name=agent.name,
                home=agent.home,
                group=agent.group,
                shell=agent.shell,
                source_dir_path=agent.source_dir_path,
                temp_path=agent.temp_path,
                target_path=agent.target_path,
                moved_aside=agent.moved_aside,
                exceptions={
                    'installation': agent.exceptions['installation']
            }
        )


    # Steps that change the host, in installation order; before the first one
    # (loading, validation, checks, leftovers) there is nothing to undo.
    _CLEANABLE_FROM = AgentStatus.INSTALLING_CREATED_SOURCE_PATH
    _CLEANABLE_TO = AgentStatus.INSTALLING_INSTALLED

    def _check_is_cleaning_needed(self, agent: AgentDTO) -> bool:
        statuses = list(AgentStatus)
        cleanable = statuses[statuses.index(self._CLEANABLE_FROM):statuses.index(self._CLEANABLE_TO) + 1]
        return agent.name is not None and agent.break_status in cleanable