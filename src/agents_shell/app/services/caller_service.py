from __future__ import annotations

import os
import pwd
from typing import Any

from ..models import Caller


class CallerService:
    """Resolve who sent the request.

    The runtime passes its own _runtime={"peer": {...}} built from SO_PEERCRED;
    a client cannot supply it (lib.runtime drops a client-sent _runtime). With
    no runtime context (local CLI fallback) the caller is this process.
    """

    def resolve(self, runtime_context: dict[str, Any] | None) -> Caller:
        peer = (runtime_context or {}).get("peer")
        if peer is None:
            if runtime_context is not None:
                raise PermissionError("Runtime could not read the caller's credentials (SO_PEERCRED)")
            return self._caller(os.getpid(), os.getuid(), via_runtime=False)
        return self._caller(int(peer["pid"]), int(peer["uid"]), via_runtime=True)

    @staticmethod
    def _caller(pid: int, uid: int, *, via_runtime: bool) -> Caller:
        try:
            account = pwd.getpwuid(uid)
        except KeyError as exc:
            raise PermissionError(f"Caller uid {uid} has no account") from exc
        groups = tuple(os.getgrouplist(account.pw_name, account.pw_gid))
        return Caller(
            pid=pid,
            uid=account.pw_uid,
            gid=account.pw_gid,
            user=account.pw_name,
            home=account.pw_dir,
            groups=groups,
            via_runtime=via_runtime,
        )
