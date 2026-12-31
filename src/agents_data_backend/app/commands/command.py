from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, ClassVar


class Command(ABC):
    """One public command = one use-case class."""

    name: ClassVar[str]

    @abstractmethod
    def execute(self, flags: dict[str, Any]) -> dict[str, Any]:
        pass

    @staticmethod
    def bool_flag(flags: dict[str, Any], name: str) -> bool:
        value = flags.get(name, False)
        if not isinstance(value, bool):
            raise ValueError(f"--{name.replace('_', '-')} must be a boolean")
        return value

    @staticmethod
    def int_flag(flags: dict[str, Any], name: str) -> int | None:
        value = flags.get(name)
        if value is None:
            return None
        try:
            number = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"--{name.replace('_', '-')} must be an integer") from exc
        if number < 0:
            raise ValueError(f"--{name.replace('_', '-')} must not be negative")
        return number

    @staticmethod
    def list_flag(flags: dict[str, Any], name: str) -> list[str] | None:
        """A comma-separated flag as names without repeats; None when the flag is absent."""
        value = flags.get(name)
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError(f"--{name.replace('_', '-')} must be a comma-separated list of names")
        names = [part.strip() for part in value.split(",")]
        if not all(names):
            raise ValueError(f"--{name.replace('_', '-')} contains an empty name")
        return list(dict.fromkeys(names))
