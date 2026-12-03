from __future__ import annotations

from dataclasses import dataclass
import datetime
from typing import Any, Mapping

from ..constants import LABEL_PREFIX


@dataclass(frozen=True)
class Label:
    """Ownership label put on every Docker resource created by the stack.

    hashkey depends only on the definition; the dates are metadata.
    """
    app_name: str
    kind: str
    service_name: str
    created_at: datetime.datetime
    updated_at: datetime.datetime
    hashkey: str

    _FIELDS = ("app_name", "kind", "service_name", "created_at", "updated_at", "hashkey")

    def to_dict(self) -> dict[str, str]:
        return {
            'app_name': self.app_name,
            'kind': self.kind,
            'service_name': self.service_name,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat(),
            'hashkey': self.hashkey
        }

    def to_docker_labels(self) -> dict[str, str]:
        return {f"{LABEL_PREFIX}.{key}": value for key, value in self.to_dict().items()}

    @classmethod
    def from_docker_labels(cls, labels: Mapping[str, Any] | None) -> Label | None:
        """Read a label back from Docker; None when any of our keys is missing or invalid."""
        if not labels:
            return None
        values = {key: labels.get(f"{LABEL_PREFIX}.{key}") for key in cls._FIELDS}
        if not all(isinstance(value, str) and value for value in values.values()):
            return None
        try:
            created_at = datetime.datetime.fromisoformat(values["created_at"])
            updated_at = datetime.datetime.fromisoformat(values["updated_at"])
        except ValueError:
            return None
        return cls(
            app_name=values["app_name"],
            kind=values["kind"],
            service_name=values["service_name"],
            created_at=created_at,
            updated_at=updated_at,
            hashkey=values["hashkey"],
        )
