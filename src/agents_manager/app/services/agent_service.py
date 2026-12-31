"""Requests to the Agents Manager runtime."""
from __future__ import annotations

import logging
from typing import Any

from .login_message import LoginMessage
from .result_message import ResultMessage
from ..socket import Socket

LOGGER = logging.getLogger(__name__)


class AgentsService:
    # Below the CLI's timeout_seconds of the matching command in agents_manager.module.json,
    # so this side reports the timeout instead of a broken connection.
    RUN_TIMEOUT_SECONDS = 930
    INSTALL_TIMEOUT_SECONDS = 570
    DELETE_TIMEOUT_SECONDS = 290
    CONFIGURE_TIMEOUT_SECONDS = 110
    LOGIN_TIMEOUT_SECONDS = 110
    CONFIGURATION_STEPS = ('apply_shell', 'apply_personality', 'apply_tools')
    LOGIN_METHODS = ('login_agent', 'login_status')
    BUSY = 'agent_busy'

    _socket: Socket

    def __init__(self, socket: Socket):
        self._socket = socket

    def install_agent(self, path: str, name: str | None = None, force: bool = False) -> dict[str, Any]:
        LOGGER.info("Requesting install_agent: path=%s name=%s force=%s", path, name, force)
        return self._request('install_agent', self.INSTALL_TIMEOUT_SECONDS, path=path, agent_name=name, force=force)

    def delete_agent(self, name: str) -> dict[str, Any]:
        LOGGER.info("Requesting remove_agent: agent=%s", name)
        return self._request('remove_agent', self.DELETE_TIMEOUT_SECONDS, agent_name=name)

    def run_agent(self, name: str, message: str) -> dict[str, Any]:
        # The message itself is private and stays out of the journal.
        LOGGER.info("Requesting run_agent: agent=%s message_characters=%s", name, len(message))
        return self._request('run_agent', self.RUN_TIMEOUT_SECONDS, agent_name=name, message=message)

    def configure_agent(self, step: str, name: str) -> dict[str, Any]:
        """Run one of CONFIGURATION_STEPS on an installed agent."""
        if step not in self.CONFIGURATION_STEPS:
            raise ValueError(f"Unknown configuration step: {step}")
        LOGGER.info("Requesting %s: agent=%s", step, name)
        return self._request(step, self.CONFIGURE_TIMEOUT_SECONDS, agent_name=name)

    def login_agent(self, name: str, provider: str | None = None, cancel: bool = False) -> dict[str, Any]:
        """Start, repeat or cancel a device-code login; the code in the answer is never logged."""
        LOGGER.info("Requesting login_agent: agent=%s provider=%s cancel=%s", name, provider, cancel)
        return self._request('login_agent', self.LOGIN_TIMEOUT_SECONDS, agent_name=name, provider=provider, cancel=cancel)

    def login_status(self, name: str) -> dict[str, Any]:
        LOGGER.info("Requesting login_status: agent=%s", name)
        return self._request('login_status', self.LOGIN_TIMEOUT_SECONDS, agent_name=name)

    def _request(self, method_name: str, timeout: float, **arguments: Any) -> dict[str, Any]:
        """status: whether the command did its work, not only whether the runtime answered."""
        response = self._socket.send(method_name=method_name, kwargs=arguments, timeout=timeout)
        if not response.successful:
            return {'status': False, 'message': self._error_message(response.error), 'result': response.result,
                    'details': response.error}
        result = response.result if isinstance(response.result, dict) else {}
        successful = result.get('successful') is True
        details, name = result.get('details') or {}, arguments.get('agent_name')
        if method_name in self.LOGIN_METHODS and details.get('status') != self.BUSY:
            message = LoginMessage.text(name, details)
        elif details.get('status') == self.BUSY:
            message = self._reasons(details)
        else:
            message = ResultMessage.text(method_name, name, successful, details)
        return {'status': successful, 'message': message, 'result': response.result}

    @staticmethod
    def _reasons(details: dict[str, Any]) -> str:
        return "; ".join(str(reason) for reason in (details.get('exceptions') or {}).values())

    @staticmethod
    def _error_message(error: Any) -> str:
        """The reason inside an error of the runtime protocol, else the whole error."""
        if not isinstance(error, dict):
            return str(error)
        details = error.get('details')
        reason = details.get('message') if isinstance(details, dict) else None
        return str(reason or error.get('message') or error)
