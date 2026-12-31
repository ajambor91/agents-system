"""Commands of agents_manager.module.json, forwarded to the Agents Manager runtime."""
from __future__ import annotations

import logging
from typing import Any

from lib.configuration import Configuration

from .agent_service import AgentsService
from ..socket import Socket

LOGGER = logging.getLogger(__name__)


class AppService:
    """Check the flags of a command and run it; the answer is always a JSON-serializable dict."""

    # Only these methods are commands: the name comes from the caller.
    COMMANDS = ('install', 'delete', 'run', 'login', 'login_status', *AgentsService.CONFIGURATION_STEPS)

    _agents_service: AgentsService
    _socket: Socket

    def __init__(self, configuration: Configuration):
        self._socket = Socket(configuration)
        self._agents_service = AgentsService(socket=self._socket)

    def exec(self, method_name: str, flags: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            if method_name not in self.COMMANDS:
                raise ValueError(f"Nieznana komenda agents_manager: {method_name}")
            return getattr(self, method_name)(flags or {})
        except Exception as exc:
            # str(exc): the result goes back as JSON through the runtime.
            LOGGER.error("Command failed: command=%s reason=%s", method_name, exc)
            return {'status': False, 'message': str(exc), 'details': str(exc)}

    def install(self, flags: dict[str, Any]) -> dict[str, Any]:
        path = self._required(flags, 'path', "Podaj katalog agenta: -p ŚCIEŻKA")
        return self._agents_service.install_agent(path, flags.get('name'), bool(flags.get('force')))

    def delete(self, flags: dict[str, Any]) -> dict[str, Any]:
        return self._agents_service.delete_agent(self._agent_name(flags))

    def run(self, flags: dict[str, Any]) -> dict[str, Any]:
        message = self._required(flags, 'message', "Podaj wiadomość dla agenta: -m WIADOMOŚĆ")
        return self._agents_service.run_agent(self._agent_name(flags), message)

    def login(self, flags: dict[str, Any]) -> dict[str, Any]:
        if flags.get('cancel') and flags.get('provider'):
            raise ValueError("--cancel przerywa bieżące logowanie; nie podawaj przy nim --provider")
        return self._agents_service.login_agent(self._agent_name(flags), flags.get('provider'), bool(flags.get('cancel')))

    def login_status(self, flags: dict[str, Any]) -> dict[str, Any]:
        return self._agents_service.login_status(self._agent_name(flags))

    def apply_shell(self, flags: dict[str, Any]) -> dict[str, Any]:
        return self._agents_service.configure_agent('apply_shell', self._agent_name(flags))

    def apply_personality(self, flags: dict[str, Any]) -> dict[str, Any]:
        return self._agents_service.configure_agent('apply_personality', self._agent_name(flags))

    def apply_tools(self, flags: dict[str, Any]) -> dict[str, Any]:
        return self._agents_service.configure_agent('apply_tools', self._agent_name(flags))

    @classmethod
    def _agent_name(cls, flags: dict[str, Any]) -> str:
        return cls._required(flags, 'name', "Podaj nazwę agenta: -n NAZWA")

    @staticmethod
    def _required(flags: dict[str, Any], name: str, reason: str) -> str:
        value = flags.get(name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(reason)
        return value
