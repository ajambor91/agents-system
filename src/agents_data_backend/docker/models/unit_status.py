from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class UnitStatus:
    """Runtime state of one container read from Docker."""
    key: str
    name: str
    state: str
    health: str | None = None
    exit_code: int | None = None
    restart_count: int = 0
    started_at: str | None = None
    problems: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return not self.problems

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "state": self.state,
            "health": self.health,
            "exit_code": self.exit_code,
            "restart_count": self.restart_count,
            "started_at": self.started_at,
            "problems": list(self.problems),
        }
