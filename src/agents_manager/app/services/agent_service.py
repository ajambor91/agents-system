from __future__ import annotations
import logging
from typing import Any
from ..socket import Socket
LOGGER = logging.getLogger(__name__)
class AgentsService:
    # Below the CLI's timeout_seconds of the matching command in agents_manager.module.json,
    # so this side reports the timeout instead of a broken connection.
    RUN_TIMEOUT_SECONDS = 930
    INSTALL_TIMEOUT_SECONDS = 570
    CONFIGURE_TIMEOUT_SECONDS = 110
    _socket: Socket
    def __init__(self, socket: Socket):
        self._socket = socket

    def run_agent(self, agent_name: str, message: str) -> dict[str, Any]:
        LOGGER.info("Sending run_agent request with agent_name: %s, message: %s", agent_name, message)
        res = self._socket.send(method_name='run_agent', kwargs={'agent_name': agent_name, 'message': message}, timeout=self.RUN_TIMEOUT_SECONDS)
        LOGGER.info("run_agent request with agent_name: %s, message: %s was sent", agent_name, message)

        return {
            'status': res.successful,
            'result': res.result
        }
    
    def install_agent(self, path: str, name: str = None, user: str = None, model: str = None, dry_run: bool = False, force: bool = False) -> dict[str, Any]:
        LOGGER.info("Sending install_agent request with path: %s, user: %s, model: %s", path, user, model)
        res = self._socket.send(method_name='install_agent', kwargs={'path': path, 'agent_name': name, 'user': user, 'model': model, 'dry_run': dry_run, 'force': force}, timeout=self.INSTALL_TIMEOUT_SECONDS)
        LOGGER.info("install_agent request with path: %s, user: %s, model: %s was sent", path, user, model)

        return {
            'status': res.successful,
            'result': res.result
        }

    def delete_agent(self, name: str, dry_run: bool = False, force: bool = False) -> dict[str, Any]:
        LOGGER.info("Sending delete_agent request with name: %s", name)
        res = self._socket.send(method_name='remove_agent', kwargs={'agent_name': name, 'dry_run': dry_run, 'force': force})
        LOGGER.info("delete_agent request with name: %s was sent", name)

        return {
            'status': res.successful,
            'result': res.result
        }

    def configure_agent(self, method_name: str, name: str) -> dict[str, Any]:
        """apply_shell or apply_personality in agents_manager_runtime."""
        if method_name not in ('apply_shell', 'apply_personality'):
            raise ValueError(f"Unknown configuration step: {method_name}")
        LOGGER.info("Sending %s request with agent_name: %s", method_name, name)
        res = self._socket.send(method_name=method_name, kwargs={'agent_name': name}, timeout=self.CONFIGURE_TIMEOUT_SECONDS)
        LOGGER.info("%s request with agent_name: %s was sent", method_name, name)

        return {
            'status': res.successful,
            'result': res.result
        }

    def list_agents(self) -> dict[str, Any]:
        pass

    def update_agent(self) -> dict[str, Any]:
        pass