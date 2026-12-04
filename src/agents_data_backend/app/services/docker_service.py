"""Docker stack operations, executed by the Docker root runtime."""
from __future__ import annotations

import logging
from typing import Any

from ..socket import Socket

LOGGER = logging.getLogger(__name__)


class DockerRuntimeError(Exception):
    """The Docker root runtime answered with an error."""

    def __init__(self, error: dict[str, Any] | None) -> None:
        error = dict(error or {})
        super().__init__(error.get("message") or "Docker runtime request failed")
        self.details = error


class DockerService:
    """Send each operation to the Docker root runtime; it builds the Docker facade."""

    _socket: Socket

    def __init__(self, socket: Socket):
        self._socket = socket

    def _send(self, method_name: str, **kwargs: Any) -> dict[str, Any]:
        LOGGER.info("Sending %s request to the Docker runtime", method_name)
        res = self._socket.send(method_name=method_name, kwargs=kwargs)
        if not res.successful:
            raise DockerRuntimeError(res.error)
        return res.result

    def refresh(self) -> dict[str, Any]:
        return self._send("refresh")

    def status(self) -> dict[str, Any]:
        return self._send("status")

    def run(self, recreate: bool = False, health_timeout: int | None = None) -> dict[str, Any]:
        return self._send("run", recreate=recreate, health_timeout=health_timeout)

    def stop(self, timeout: int | None = None) -> dict[str, Any]:
        return self._send("stop", timeout=timeout)

    def remove(self, timeout: int | None = None) -> dict[str, Any]:
        return self._send("remove", timeout=timeout)
