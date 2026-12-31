"""Request of the runtime JSON-over-Unix-socket protocol."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .caller import Caller
    from .peer_credentials import PeerCredentials


class Request:
    """One newline-terminated JSON request.

    payload carries method and kwargs; module_name is optional here, because a
    single-application runtime does not use it. A dispatcher that routes by
    module validates it itself.
    """

    def __init__(self, body: dict[str, Any]) -> None:
        self._validate(body)

        self._operation = body["operation"]
        self._payload = body["payload"]
        self._request_id = body["request_id"]
        self._metadata = body.get("metadata", {})
        self._peer: PeerCredentials | None = None
        self._caller: Caller | None = None
        self._is_caller_gone: Callable[[], bool] | None = None

    @property
    def operation(self) -> str:
        return self._operation

    @property
    def payload(self) -> dict[str, Any]:
        return self._payload

    @property
    def request_id(self) -> str:
        return self._request_id

    @property
    def metadata(self) -> dict[str, Any]:
        return self._metadata

    @property
    def peer(self) -> PeerCredentials | None:
        """Kernel-reported credentials of the connected process; never taken from the body."""
        return self._peer

    def bind_peer(self, peer: PeerCredentials | None) -> None:
        """Called by the request handler with the connection's SO_PEERCRED."""
        self._peer = peer

    @property
    def caller(self) -> Caller | None:
        """Who asks, as the runtime's gate established; None without a gate."""
        return self._caller

    def bind_caller(self, caller: Caller) -> None:
        """Called by the runtime once its gate has admitted the request."""
        self._caller = caller

    @property
    def caller_gone(self) -> bool:
        """Whether the caller has closed its connection, so that nobody waits for the response."""
        return self._is_caller_gone is not None and self._is_caller_gone()

    def bind_caller_check(self, is_caller_gone: Callable[[], bool]) -> None:
        """Called by the request handler, which owns the connection."""
        self._is_caller_gone = is_caller_gone

    @staticmethod
    def _validate(body: dict[str, Any]) -> None:
        if not isinstance(body, dict):
            raise TypeError("Request body must be a dict")

        if not body.get("operation"):
            raise ValueError("Request field 'operation' cannot be empty")

        if not body.get("request_id"):
            raise ValueError("Request field 'request_id' cannot be empty")

        payload = body.get("payload")

        if not isinstance(payload, dict) or not payload:
            raise ValueError("Request field 'payload' cannot be empty")

        if not payload.get("method"):
            raise ValueError("Request payload field 'method' cannot be empty")

        if not isinstance(payload.get("kwargs", {}), dict):
            raise ValueError("Request payload field 'kwargs' must be an object")
