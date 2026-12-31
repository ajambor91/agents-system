from __future__ import annotations

from collections import OrderedDict
import re
import threading
import time

from ..models import Caller, SessionState


class SessionService:
    """Shell sessions: the state kept between commands, in the runtime's memory.

    A session belongs to the account that created it: the key is the uid from
    SO_PEERCRED plus the id the client chose, so the same id sent by another
    account is another session. Sessions end after IDLE_SECONDS without use,
    when their account opens more than MAX_PER_USER, or with the runtime.
    """

    ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
    MAX_PER_USER = 32
    IDLE_SECONDS = 24 * 3600

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # Per uid, least recently used first: id -> (last use, state).
        self._sessions: dict[int, OrderedDict[str, tuple[float, SessionState]]] = {}

    @classmethod
    def validate_id(cls, session_id: str) -> str:
        if not cls.ID_PATTERN.fullmatch(session_id):
            raise ValueError("--session must be 1..64 characters: letters, digits, '.', '_' or '-'")
        return session_id

    def get(self, caller: Caller, session_id: str) -> SessionState | None:
        with self._lock:
            entry = self._live(caller.uid).get(session_id)
            return entry[1] if entry else None

    def save(self, caller: Caller, session_id: str, state: SessionState) -> None:
        with self._lock:
            sessions = self._live(caller.uid)
            sessions[session_id] = (time.monotonic(), state)
            sessions.move_to_end(session_id)
            while len(sessions) > self.MAX_PER_USER:
                sessions.popitem(last=False)

    def _live(self, uid: int) -> OrderedDict[str, tuple[float, SessionState]]:
        sessions = self._sessions.setdefault(uid, OrderedDict())
        oldest_allowed = time.monotonic() - self.IDLE_SECONDS
        for session_id in [key for key, (used, _) in sessions.items() if used < oldest_allowed]:
            del sessions[session_id]
        return sessions
