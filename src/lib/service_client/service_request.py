from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class ServiceRequest:
    """One deed: what the seal names, and the GraphQL that asks for exactly that."""

    service: str
    action: str
    resource: str
    # One operation with one root field.
    query: str
    variables: Mapping[str, Any] = field(default_factory=dict)
