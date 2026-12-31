from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class SessionState:
    """What one command of a shell session leaves for the next one."""

    cwd: str
    environment: dict[str, str] = field(default_factory=dict)
