from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..enums import LabelStatus, UnitKind
from .unit_check import UnitCheck


def _empty() -> dict[UnitKind, list[UnitCheck]]:
    return {kind: [] for kind in UnitKind}


@dataclass
class StatePlan:
    """Result of ComposeService.check_current_state(): what to create and what to check."""
    to_create: dict[UnitKind, list[UnitCheck]] = field(default_factory=_empty)
    to_check: dict[UnitKind, list[UnitCheck]] = field(default_factory=_empty)

    def checked(self, kind: UnitKind, *statuses: LabelStatus) -> list[UnitCheck]:
        units = self.to_check[kind]
        return [unit for unit in units if not statuses or unit.status in statuses]

    def find(self, kind: UnitKind, key: str) -> UnitCheck | None:
        for unit in (*self.to_create[kind], *self.to_check[kind]):
            if unit.key == key:
                return unit
        return None

    @property
    def conflicts(self) -> list[UnitCheck]:
        return [unit for kind in UnitKind for unit in self.checked(kind, LabelStatus.FOREIGN)]

    @property
    def drifted(self) -> list[UnitCheck]:
        return [unit for kind in UnitKind for unit in self.checked(kind, LabelStatus.DRIFTED)]

    def to_dict(self) -> dict[str, Any]:
        return {
            "to_create": {kind.value: [u.to_dict() for u in units] for kind, units in self.to_create.items()},
            "to_check": {kind.value: [u.to_dict() for u in units] for kind, units in self.to_check.items()},
            "conflicts": [unit.to_dict() for unit in self.conflicts],
            "drifted": [unit.to_dict() for unit in self.drifted],
        }
