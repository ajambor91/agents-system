"""Who asks: the account a request is judged by."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol


class CallForwarder(Protocol):
    """Seals who asked, for the next runtime (lib.ipc_gate.CallAttestor)."""

    def attest(self, caller: Caller, runtime_name: str, payload: Mapping[str, Any]) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class Caller:
    """account comes from the kernel (SO_PEERCRED) or from a sealed attestation, never from the body.

    via: the runtime that attested the caller; None for a direct connection.
    """

    account: str
    uid: int
    via: str | None = None
    forwarder: CallForwarder | None = field(default=None, repr=False, compare=False)

    def metadata_for(self, runtime_name: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Request metadata that tells runtime_name on whose behalf payload is sent."""
        return {} if self.forwarder is None else self.forwarder.attest(self, runtime_name, payload)
