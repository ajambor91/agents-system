from __future__ import annotations

import logging
from typing import Any

from ..commands import Command, ShellExecCommand
from ..policies import AllowAllPolicy, CommandPolicy
from .caller_service import CallerService
from .execution_service import ExecutionService
from .session_service import SessionService


LOGGER = logging.getLogger(__name__)


class AppService:
    """Dispatch a public command name to its use-case class."""

    _commands: dict[str, Command]

    def __init__(
        self,
        policy: CommandPolicy | None = None,
        executor: ExecutionService | None = None,
        callers: CallerService | None = None,
        sessions: SessionService | None = None,
    ) -> None:
        commands: list[Command] = [
            ShellExecCommand(
                callers or CallerService(),
                policy or AllowAllPolicy(),
                executor or ExecutionService(),
                sessions or SessionService(),
            ),
        ]
        self._commands = {command.name: command for command in commands}

    @property
    def command_names(self) -> list[str]:
        return sorted(self._commands)

    def exec(
        self,
        method_name: str,
        flags: dict[str, Any] | None = None,
        runtime_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            command = self._commands.get(method_name)
            if command is None:
                raise LookupError(f"Cannot find requested action: {method_name}")
            result = command.execute(flags or {}, runtime_context)
            if not isinstance(result, dict):
                raise TypeError("Requested action returns unknown type")
            return result
        except Exception as exc:
            LOGGER.exception("Shell action failed: action=%s", method_name)
            return {
                "status": "failed",
                "action": method_name,
                "error": type(exc).__name__,
                "details": getattr(exc, "details", str(exc)),
            }
