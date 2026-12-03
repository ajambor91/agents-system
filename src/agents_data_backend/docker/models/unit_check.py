from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..enums import LabelStatus, UnitKind
from .label import Label


@dataclass(frozen=True)
class UnitCheck:
    """One compose unit compared with Docker.

    status is None when the resource does not exist yet (to create).
    """
    kind: UnitKind
    key: str
    name: str
    definition: Any
    expected_label: Label
    status: LabelStatus | None = None
    docker_object: Any | None = None

    @property
    def exists(self) -> bool:
        return self.docker_object is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "key": self.key,
            "name": self.name,
            "status": self.status.value if self.status is not None else "missing",
        }
