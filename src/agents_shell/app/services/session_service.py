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

    A session runs one command at a time: every command starts from a copy of
    the state and leaves a whole new one, so of two at once one would be lost.
    The command holds the reservation from before get until after save; another
    one is refused, never queued. A reserved session does not end: when all of
    an account are reserved, it may have more than MAX_PER_USER for a moment.
    """

    ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
    MAX_PER_USER = 32
    IDLE_SECONDS = 24 * 3600

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # Per uid, least recently used first: id -> (last use, state).
        self._sessions: dict[int, OrderedDict[str, tuple[float, SessionState]]] = {}
        # (uid, id) of the sessions with a command under way, also ones without a state yet.
        self._reserved: set[tuple[int, str]] = set()

    @classmethod
    def validate_id(cls, session_id: str) -> str:
        if not cls.ID_PATTERN.fullmatch(session_id):
            raise ValueError("--session must be 1..64 characters: letters, digits, '.', '_' or '-'")
        return session_id

    def reserve(self, caller: Caller, session_id: str) -> bool:
        """Take the session for one command; False, without waiting, when another one has it."""
        key = (caller.uid, session_id)
        with self._lock:
            if key in self._reserved:
                return False
            self._reserved.add(key)
            return True

    def release(self, caller: Caller, session_id: str) -> None:
        """Only for the caller whose reserve() returned True."""
        with self._lock:
            self._reserved.discard((caller.uid, session_id))

    def get(self, caller: Caller, session_id: str) -> SessionState | None:
        """The state a command starts from; reading it counts as use of the session."""
        with self._lock:
            sessions = self._live(caller.uid)
            if session_id not in sessions:
                return None
            _, state = sessions[session_id]
            self._put(sessions, session_id, state)
            return state

    def save(self, caller: Caller, session_id: str, state: SessionState) -> None:
        with self._lock:
            sessions = self._live(caller.uid)
            self._put(sessions, session_id, state)
            idle = [key for key in sessions if key != session_id and (caller.uid, key) not in self._reserved]
            for key in idle[:max(0, len(sessions) - self.MAX_PER_USER)]:
                del sessions[key]

    @staticmethod
    def _put(sessions: OrderedDict[str, tuple[float, SessionState]], session_id: str, state: SessionState) -> None:
        sessions[session_id] = (time.monotonic(), state)
        sessions.move_to_end(session_id)

    def _live(self, uid: int) -> OrderedDict[str, tuple[float, SessionState]]:
        sessions = self._sessions.setdefault(uid, OrderedDict())
        oldest_allowed = time.monotonic() - self.IDLE_SECONDS
        for session_id in [key for key, (used, _) in sessions.items()
                           if used < oldest_allowed and (uid, key) not in self._reserved]:
            del sessions[session_id]
        return sessions
