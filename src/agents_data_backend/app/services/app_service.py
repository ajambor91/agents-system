from __future__ import annotations

import logging
from typing import Any

from lib.configuration import Configuration

from ..commands import (
    Command,
    DockerStatusCommand,
    DockerRefreshCommand,
    DockerUpCommand,
    DockerStopCommand,
    DockerRemoveCommand,
)
from ..socket import Socket
from .docker_service import DockerService


LOGGER = logging.getLogger(__name__)


class AppService:
    """Dispatch a public command name to its use-case class."""

    _socket: Socket
    _docker_service: DockerService
    _commands: dict[str, Command]

    def __init__(self, configuration: Configuration):
        self._socket = Socket(configuration)
        self._docker_service = DockerService(socket=self._socket)
        commands: list[Command] = [
            DockerStatusCommand(self._docker_service),
            DockerRefreshCommand(self._docker_service),
            DockerUpCommand(self._docker_service),
            DockerStopCommand(self._docker_service),
            DockerRemoveCommand(self._docker_service),
        ]
        self._commands = {command.name: command for command in commands}

    @property
    def command_names(self) -> list[str]:
        return sorted(self._commands)

    def exec(
            self,
            method_name: str,
            flags: dict[str, Any] | None = None
        ) -> dict[str, Any]:
        try:
            command = self._commands.get(method_name)
            if command is None:
                raise LookupError(f"Cannot find requested action: {method_name}")
            result = command.execute(flags or {})
            if not isinstance(result, dict):
                raise TypeError("Requested action returns unknown type")
            return result
        except Exception as exc:
            LOGGER.exception("Backend action failed: action=%s", method_name)
            return {
                "status": "failed",
                "action": method_name,
                "error": type(exc).__name__,
                "details": getattr(exc, "details", str(exc)),
            }

    def connect_docker_runtime(self) -> dict[str, Any]:
        """The Docker root runtime calls this through the shared runtime after it starts."""
        try:
            LOGGER.info("Received request for connect to the Docker runtime")
            self._socket.connect()
            return {"Status": "connected"}
        except Exception as exc:
            return {"Status": "disconnected", "details": getattr(exc, "details", str(exc))}
