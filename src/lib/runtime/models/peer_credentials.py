"""Credentials of the process on the other end of a runtime connection."""

from __future__ import annotations

import socket
import struct
from dataclasses import dataclass
from typing import Any

_UCRED = struct.Struct("3i")


@dataclass(frozen=True, slots=True)
class PeerCredentials:
    """pid, uid and gid the kernel reports for a Unix socket peer (SO_PEERCRED).

    The kernel fills these in when the client connects, so unlike anything in
    the request body they cannot be forged by the client.
    """

    pid: int
    uid: int
    gid: int

    @classmethod
    def from_socket(cls, connection: socket.socket) -> PeerCredentials | None:
        """Read SO_PEERCRED; None when the socket is not a Unix socket or the platform lacks it."""
        option = getattr(socket, "SO_PEERCRED", None)
        if option is None or connection.family != socket.AF_UNIX:
            return None
        try:
            raw = connection.getsockopt(socket.SOL_SOCKET, option, _UCRED.size)
        except OSError:
            return None
        pid, uid, gid = _UCRED.unpack(raw)
        return cls(pid=pid, uid=uid, gid=gid)

    def to_dict(self) -> dict[str, Any]:
        return {"pid": self.pid, "uid": self.uid, "gid": self.gid}
