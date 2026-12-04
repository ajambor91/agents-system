from abc import ABC, abstractmethod
class AgentRuntimeRemove(ABC):

    @abstractmethod
    def remove_agent(self, agent_name):
        pass

    @abstractmethod
    def finish_pending_deletion(self, agent_name: str) -> bool:
        """Finish a deletion the runtime left unfinished; False when none was pending."""
        pass
