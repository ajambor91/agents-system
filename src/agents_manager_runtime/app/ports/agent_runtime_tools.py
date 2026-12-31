from abc import ABC, abstractmethod
from typing import Any


class AgentRuntimeTools(ABC):
    """Tools of an agent in the agent runtime: its MCP server and its tool policy."""

    @abstractmethod
    def gateway_user(self) -> str:
        """The account that runs agent turns, and so starts the agents' MCP servers."""
        pass

    @abstractmethod
    def apply_tools(self, agent_name: str, server_name: str, server: dict[str, Any], tools_policy: dict[str, Any]) -> bool:
        """Register the agent's MCP server, then replace the agent's tool policy."""
        pass

    @abstractmethod
    def apply_tools_policy(self, agent_name: str, tools_policy: dict[str, Any]) -> bool:
        """Replace the agent's tool policy only: an agent without its own MCP server."""
        pass

    @abstractmethod
    def remove_tools(self, server_name: str) -> bool:
        """Remove the agent's MCP server; a missing server needs nothing."""
        pass
