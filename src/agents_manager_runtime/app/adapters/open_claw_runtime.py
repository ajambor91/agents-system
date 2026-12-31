from ..ports import (AgentRuntimeApplyPersonality, AgentRuntimeInstall, AgentRuntimeLogin, AgentRuntimeRemove,
                     AgentRuntimeRun, AgentRuntimeTools, PendingLogin)
from lib.configuration import Configuration
from ..open_claw import OpenClawFacade
class OpenClawRuntime(AgentRuntimeApplyPersonality, AgentRuntimeInstall, AgentRuntimeLogin, AgentRuntimeRemove,
                      AgentRuntimeRun, AgentRuntimeTools):
    _configuration: Configuration
    _openclaw_facade: OpenClawFacade
    def __init__(self, configuration: Configuration):
        super().__init__()
        self._configuration = configuration
        self._openclaw_facade = OpenClawFacade()


    def add_agent(self, agent_name: str, agent_home: str, agent_model: str, force: bool) -> bool:
        return self._openclaw_facade.add_agent(agent_name, agent_home, agent_model, force)

    def agent_exists(self, agent_name: str) -> bool:
        return self._openclaw_facade.agent_exists(agent_name)

    def remove_agent(self, agent_name: str) -> bool:
        return self._openclaw_facade.remove_agent(agent_name)

    def finish_pending_deletion(self, agent_name: str) -> bool:
        return self._openclaw_facade.finish_pending_deletion(agent_name)

    def gateway_user(self) -> str:
        return self._openclaw_facade.gateway_user()

    def apply_tools(self, agent_name: str, server_name: str, server: dict, tools_policy: dict) -> bool:
        self._openclaw_facade.set_mcp_server(server_name, server)
        return self._openclaw_facade.set_agent_tools(agent_name, tools_policy)

    def apply_tools_policy(self, agent_name: str, tools_policy: dict) -> bool:
        return self._openclaw_facade.set_agent_tools(agent_name, tools_policy)

    def remove_tools(self, server_name: str) -> bool:
        return self._openclaw_facade.unset_mcp_server(server_name)

    def apply_identity(self, agent_name: str, agent_home: str) -> bool:
        return self._openclaw_facade.apply_identity(agent_name, agent_home)

    def run_agent(self, agent_name: str,message: str, timeout: int = 0) -> str:
        return self._openclaw_facade.run_agent(agent_name, message, timeout)

    def start_login(self, agent_name: str, provider: str, profile_id: str) -> PendingLogin:
        return self._openclaw_facade.start_login(agent_name, provider, profile_id)

    def auth_status(self, agent_name: str) -> dict:
        return self._openclaw_facade.auth_status(agent_name)
