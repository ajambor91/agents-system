from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .unit_status import UnitStatus


@dataclass(frozen=True)
class StackStatus:
    """Aggregated health of the stack: healthy, degraded or down."""
    overall: str
    units: tuple[UnitStatus, ...] = field(default_factory=tuple)
    problems: tuple[str, ...] = field(default_factory=tuple)

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    DOWN = "down"

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall": self.overall,
            "units": [unit.to_dict() for unit in self.units],
            "problems": list(self.problems),
        }
