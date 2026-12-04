from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, ClassVar


class Command(ABC):
    """One public command = one use-case class.

    runtime_context is the runtime's own _runtime value (caller credentials),
    or None when the module runs locally without the runtime.
    """

    name: ClassVar[str]

    @abstractmethod
    def execute(self, flags: dict[str, Any], runtime_context: dict[str, Any] | None) -> dict[str, Any]:
        pass

    @staticmethod
    def str_flag(flags: dict[str, Any], name: str, *, required: bool = False) -> str | None:
        value = flags.get(name)
        if value is None:
            if required:
                raise ValueError(f"--{name.replace('_', '-')} is required")
            return None
        if not isinstance(value, str):
            raise ValueError(f"--{name.replace('_', '-')} must be a string")
        return value

    @staticmethod
    def int_flag(flags: dict[str, Any], name: str) -> int | None:
        value = flags.get(name)
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError(f"--{name.replace('_', '-')} must be an integer")
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"--{name.replace('_', '-')} must be an integer") from exc
