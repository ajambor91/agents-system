"""Used operation numbers, kept in the memory of one process."""

from __future__ import annotations

import threading
from typing import Any

from .exceptions import Refused


class ReplayGuard:
    """Each operationId counts once per subject until the request expires.

    The numbers are lost with the process, so requests issued before it started are refused.
    """

    def __init__(self, started_at: int) -> None:
        self._started_at = started_at
        self._used: dict[tuple[str, str], int] = {}
        self._lock = threading.Lock()

    def claim(self, document: dict[str, Any], now: int) -> None:
        number = (document["subject"], document["operationId"])
        with self._lock:
            for old in [used for used, expires in self._used.items() if expires <= now]:
                del self._used[old]
            if number in self._used or document["iat"] < self._started_at:
                raise Refused("REPLAYED")
            self._used[number] = document["exp"]
