from __future__ import annotations

from dataclasses import dataclass

from .caller import Caller


@dataclass(frozen=True, slots=True)
class ShellRequest:
    """One validated command to run: what, where, for how long and for whom."""

    caller: Caller
    command: str
    cwd: str
    timeout_seconds: int
