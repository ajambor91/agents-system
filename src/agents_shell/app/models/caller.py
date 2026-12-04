from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Caller:
    """The Linux account a command runs as: the process that sent the request.

    In the runtime the identity comes from SO_PEERCRED; without the runtime
    (local CLI fallback) it is the current process.
    """

    pid: int
    uid: int
    gid: int
    user: str
    home: str
    groups: tuple[int, ...]
    via_runtime: bool

    def to_dict(self) -> dict[str, object]:
        return {"pid": self.pid, "uid": self.uid, "gid": self.gid, "user": self.user, "home": self.home}
