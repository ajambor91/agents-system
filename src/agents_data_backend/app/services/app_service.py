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
    DockerRestartCommand,
    DockerRemoveCommand,
)
from .docker_service import DockerService


LOGGER = logging.getLogger(__name__)


class AppService:
    """Dispatch a public command name to its use-case class."""

    _docker_service: DockerService
    _commands: dict[str, Command]

    def __init__(self, configuration: Configuration):
        self._docker_service = DockerService(configuration)
        commands: list[Command] = [
            DockerStatusCommand(self._docker_service),
            DockerRefreshCommand(self._docker_service),
            DockerUpCommand(self._docker_service),
            DockerStopCommand(self._docker_service),
            DockerRestartCommand(self._docker_service),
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
            # The stack reports units that did not start in "failed"; the command did not do its work then.
            return {"status": "failed" if result.get("failed") else "completed", **result}
        except Exception as exc:
            LOGGER.exception("Backend action failed: action=%s", method_name)
            return {
                "status": "failed",
                "action": method_name,
                "error": type(exc).__name__,
                "details": getattr(exc, "details", str(exc)),
            }
