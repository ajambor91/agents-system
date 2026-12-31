"""Seals who asked, when one runtime calls another on somebody's behalf."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any

from lib.authorization import ATTESTATION, seal
from lib.office import OfficeFiles
from lib.runtime import Caller

from .requested_resource import payload_sha256, requested_resource


class CallAttestor:
    LIFETIME_SECONDS = 60

    def __init__(self, runtime_name: str, office: OfficeFiles, clock: Callable[[], float] = time.time) -> None:
        self._runtime_name = runtime_name
        self._office = office
        self._clock = clock

    def attest(self, caller: Caller, runtime_name: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Metadata for one request to runtime_name. The key is read each time, so a new one works at once."""
        now = int(self._clock())
        document = {
            "subject": caller.account, "uid": caller.uid, "aud": runtime_name, "action": "call",
            "resource": requested_resource(runtime_name, payload), "bodySha256": payload_sha256(payload),
            "operationId": str(uuid.uuid4()), "iat": now, "exp": now + self.LIFETIME_SECONDS,
        }
        return {"attestation": seal(ATTESTATION, document, self._office.signing_key(self._runtime_name))}
