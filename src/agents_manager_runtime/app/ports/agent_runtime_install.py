from abc import ABC, abstractmethod
class AgentRuntimeInstall(ABC):

    @abstractmethod
    def add_agent(self, agent_name: str, agent_home: str, agent_model: str, force: bool):
        pass

    @abstractmethod
    def agent_exists(self, agent_name: str) -> bool:
        """Whether the agent runtime already has an agent with this id."""
        pass
