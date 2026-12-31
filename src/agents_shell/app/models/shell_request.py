from __future__ import annotations

from dataclasses import dataclass

from .caller import Caller
from .session_state import SessionState


@dataclass(frozen=True, slots=True)
class ShellRequest:
    """One validated command to run: what, where, for how long and for whom.

    With a session, state is what its previous command left (None for the first
    one). cwd_from_session marks a cwd taken from that state, not from the caller.
    """

    caller: Caller
    command: str
    cwd: str
    timeout_seconds: int
    session: str | None = None
    state: SessionState | None = None
    cwd_from_session: bool = False
