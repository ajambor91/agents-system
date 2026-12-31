from __future__ import annotations

from dataclasses import replace
import logging
from typing import Any, ClassVar

from ..models import PolicyDecision, ShellRequest
from ..policies import CommandPolicy
from ..services.caller_service import CallerService
from ..services.execution_service import ExecutionService
from ..services.session_service import SessionService
from .command import Command


LOGGER = logging.getLogger(__name__)


class ShellExecCommand(Command):
    """Validate, check against the policy, run as the caller, report.

    Every request is logged (journal in the runtime): caller, decision and,
    when it ran, exit code and duration. With --session the command starts from
    the state (directory, exported variables) the session's last command left;
    while that one is still running, the answer is session_busy.
    """

    name: ClassVar[str] = "shell_exec"

    MAX_COMMAND_BYTES = 64 * 1024
    DEFAULT_TIMEOUT_SECONDS = 300
    MAX_TIMEOUT_SECONDS = 3600
    LOG_COMMAND_CHARS = 200

    def __init__(self, callers: CallerService, policy: CommandPolicy, executor: ExecutionService,
                 sessions: SessionService) -> None:
        self._callers = callers
        self._policy = policy
        self._executor = executor
        self._sessions = sessions

    def execute(self, flags: dict[str, Any], runtime_context: dict[str, Any] | None) -> dict[str, Any]:
        caller = self._callers.resolve(runtime_context)
        session = self._session(flags, runtime_context)
        cwd = self._cwd(flags)
        request = ShellRequest(
            caller=caller,
            command=self._command(flags),
            cwd=cwd or caller.home,
            timeout_seconds=self._timeout(flags),
            session=session,
        )
        if session is None:
            return self._run(request)
        if not self._sessions.reserve(caller, session):
            return self._busy(request)
        try:
            state = self._sessions.get(caller, session)
            if state is not None:
                request = replace(request, state=state, cwd=cwd or state.cwd, cwd_from_session=cwd is None)
            return self._run(request)
        finally:
            self._sessions.release(caller, session)

    def _run(self, request: ShellRequest) -> dict[str, Any]:
        """Ask the policy, run, keep the state; a session is already reserved for this request."""
        caller = request.caller
        decision = self._decide(request)
        summary = self._summary(request)
        if not decision.allowed:
            LOGGER.warning("Shell command denied: user=%s uid=%s pid=%s rule=%s command=%r",
                           caller.user, caller.uid, caller.pid, decision.rule, summary)
            return {
                "status": "denied",
                "user": caller.user,
                "decision": decision.to_dict(),
            }
        LOGGER.info("Shell command started: user=%s uid=%s pid=%s session=%s cwd=%s rule=%s command=%r",
                    caller.user, caller.uid, caller.pid, request.session or "-", request.cwd, decision.rule, summary)
        result = self._executor.run(request)
        LOGGER.info("Shell command finished: user=%s uid=%s returncode=%s timed_out=%s duration_ms=%s",
                    caller.user, caller.uid, result.returncode, result.timed_out, result.duration_ms)
        response = {
            "status": "timeout" if result.timed_out else "completed",
            "user": caller.user,
            "cwd": request.cwd,
            "decision": decision.to_dict(),
            **result.to_dict(),
        }
        if request.session:
            if result.state is not None:
                self._sessions.save(caller, request.session, result.state)
            kept = result.state or request.state
            response["session"] = {
                "id": request.session,
                "cwd": kept.cwd if kept else caller.home,
                "saved": result.state is not None,
            }
        return response

    def _busy(self, request: ShellRequest) -> dict[str, Any]:
        """Refused before the policy and bash: the command has not run and may be sent again."""
        caller = request.caller
        LOGGER.warning("Shell session busy: user=%s uid=%s pid=%s session=%s command=%r",
                       caller.user, caller.uid, caller.pid, request.session, self._summary(request))
        return {
            "status": "session_busy",
            "user": caller.user,
            "session": {"id": request.session},
            "message": f"Sesja {request.session} wykonuje inne polecenie, więc tego nie uruchomiono. "
                       "Ponów je, gdy tamto się skończy, albo użyj innej sesji.",
        }

    def _summary(self, request: ShellRequest) -> str:
        return request.command[: self.LOG_COMMAND_CHARS]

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

    def _cwd(self, flags: dict[str, Any]) -> str | None:
        cwd = self.str_flag(flags, "cwd") or None
        if cwd is not None and (not cwd.startswith("/") or "\x00" in cwd):
            raise ValueError("--cwd must be an absolute path")
        return cwd

    def _session(self, flags: dict[str, Any], runtime_context: dict[str, Any] | None) -> str | None:
        session = self.str_flag(flags, "session") or None
        if session is None:
            return None
        if runtime_context is None:
            # Sessions live in the runtime's memory; a local run would forget them silently.
            raise ValueError("--session needs the shell runtime, which is not running")
        return self._sessions.validate_id(session)

    def _timeout(self, flags: dict[str, Any]) -> int:
        timeout = self.int_flag(flags, "timeout")
        if timeout is None:
            return self.DEFAULT_TIMEOUT_SECONDS
        if not 1 <= timeout <= self.MAX_TIMEOUT_SECONDS:
            raise ValueError(f"--timeout must be between 1 and {self.MAX_TIMEOUT_SECONDS} seconds")
        return timeout
