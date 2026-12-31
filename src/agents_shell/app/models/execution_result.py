from __future__ import annotations

from dataclasses import dataclass

from .session_state import SessionState


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """Outcome of one bash process; state is set when a session command saved its state."""

    returncode: int
    stdout: str
    stderr: str
    stdout_truncated: bool
    stderr_truncated: bool
    timed_out: bool
    duration_ms: int
    state: SessionState | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "returncode": self.returncode,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "stdout_truncated": self.stdout_truncated,
            "stderr_truncated": self.stderr_truncated,
            "timed_out": self.timed_out,
            "duration_ms": self.duration_ms,
        }
