from __future__ import annotations

import logging
from typing import Any, ClassVar

from ..models import PolicyDecision, ShellRequest
from ..policies import CommandPolicy
from ..services.caller_service import CallerService
from ..services.execution_service import ExecutionService
from .command import Command


LOGGER = logging.getLogger(__name__)


class ShellExecCommand(Command):
    """Validate, check against the policy, run as the caller, report.

    Every request is logged (journal in the runtime): caller, decision and,
    when it ran, exit code and duration.
    """

    name: ClassVar[str] = "shell_exec"

    MAX_COMMAND_BYTES = 64 * 1024
    DEFAULT_TIMEOUT_SECONDS = 300
    MAX_TIMEOUT_SECONDS = 3600
    LOG_COMMAND_CHARS = 200

    def __init__(self, callers: CallerService, policy: CommandPolicy, executor: ExecutionService) -> None:
        self._callers = callers
        self._policy = policy
        self._executor = executor

    def execute(self, flags: dict[str, Any], runtime_context: dict[str, Any] | None) -> dict[str, Any]:
        caller = self._callers.resolve(runtime_context)
        request = ShellRequest(
            caller=caller,
            command=self._command(flags),
            cwd=self._cwd(flags, caller.home),
            timeout_seconds=self._timeout(flags),
        )
        decision = self._decide(request)
        summary = request.command[: self.LOG_COMMAND_CHARS]
        if not decision.allowed:
            LOGGER.warning("Shell command denied: user=%s uid=%s pid=%s rule=%s command=%r",
                           caller.user, caller.uid, caller.pid, decision.rule, summary)
            return {
                "status": "denied",
                "user": caller.user,
                "decision": decision.to_dict(),
            }
        LOGGER.info("Shell command started: user=%s uid=%s pid=%s cwd=%s rule=%s command=%r",
                    caller.user, caller.uid, caller.pid, request.cwd, decision.rule, summary)
        result = self._executor.run(request)
        LOGGER.info("Shell command finished: user=%s uid=%s returncode=%s timed_out=%s duration_ms=%s",
                    caller.user, caller.uid, result.returncode, result.timed_out, result.duration_ms)
        return {
            "status": "timeout" if result.timed_out else "completed",
            "user": caller.user,
            "cwd": request.cwd,
            "decision": decision.to_dict(),
            **result.to_dict(),
        }

    def _decide(self, request: ShellRequest) -> PolicyDecision:
        try:
            return self._policy.check(request)
        except Exception as exc:
            LOGGER.exception("Shell policy failed; refusing the command")
            return PolicyDecision.deny("policy-error", f"{type(exc).__name__}: {exc}")

    def _command(self, flags: dict[str, Any]) -> str:
        command = self.str_flag(flags, "command", required=True)
        if not command.strip():
            raise ValueError("--command must not be empty")
        if "\x00" in command:
            raise ValueError("--command must not contain NUL bytes")
        if len(command.encode("utf-8")) > self.MAX_COMMAND_BYTES:
            raise ValueError(f"--command exceeds {self.MAX_COMMAND_BYTES} bytes")
        return command

    def _cwd(self, flags: dict[str, Any], home: str) -> str:
        cwd = self.str_flag(flags, "cwd") or home
        if not cwd.startswith("/") or "\x00" in cwd:
            raise ValueError("--cwd must be an absolute path")
        return cwd

    def _timeout(self, flags: dict[str, Any]) -> int:
        timeout = self.int_flag(flags, "timeout")
        if timeout is None:
            return self.DEFAULT_TIMEOUT_SECONDS
        if not 1 <= timeout <= self.MAX_TIMEOUT_SECONDS:
            raise ValueError(f"--timeout must be between 1 and {self.MAX_TIMEOUT_SECONDS} seconds")
        return timeout
