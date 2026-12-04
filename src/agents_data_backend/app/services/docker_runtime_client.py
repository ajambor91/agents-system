"""Client of the root Docker runtime (agents-system-docker.service)."""
from __future__ import annotations

import logging
from typing import Any

from lib.configuration import Configuration
from lib.unix_socket import SocketClient, SocketClientBuilder, SocketConfiguration
from lib.unix_socket.exceptions.connection import UnixSocketConnectionException

from ...docker.interfaces import DockerManager as DockerManagerApi
from ...runtime import DOCKER_RUNTIME_MODULE


LOGGER = logging.getLogger(__name__)


class DockerRuntimeUnavailable(Exception):
    """The root runtime cannot be reached and no request was sent."""


class DockerRuntimeError(Exception):
    """The root runtime answered with an error."""

    def __init__(self, error: dict[str, Any] | None) -> None:
        error = dict(error or {})
        super().__init__(error.get("message") or "Docker runtime request failed")
        self.details = error


class DockerRuntimeClient(DockerManagerApi):
    """Send DockerManager calls to the root runtime, one connection per call.

    Only a missing or refusing socket raises DockerRuntimeUnavailable, before
    anything is sent. Once a request is sent, every failure is raised as is:
    the caller must not repeat a mutating operation.
    """

    CONNECT_TIMEOUT = 10
    # docker_up may build images and wait for healthchecks.
    REQUEST_TIMEOUT = 1800

    def __init__(self, configuration: Configuration) -> None:
        settings = type(configuration)
        self._socket_configuration = SocketConfiguration(
            socket_path=settings.SYSTEM_DOCKER_RUNTIME_SOCKET,
            maximum_response_bytes=int(settings.MAX_MESSAGE_BYTES_BASE) * int(settings.MAX_MESSAGE_BYTES_MULTIPLIER),
            connect_timeout=self.CONNECT_TIMEOUT,
            request_timeout=self.REQUEST_TIMEOUT,
        )

    def _client(self) -> SocketClient:
        return SocketClientBuilder().create(self._socket_configuration).get()

    def is_available(self) -> bool:
        return self._client().socket_exists()

    def _call(self, method: str, **kwargs: Any) -> dict[str, Any]:
        client = self._client()
        if not client.socket_exists():
            raise DockerRuntimeUnavailable(f"Docker runtime socket not found: {self._socket_configuration.socket_path}")
        try:
            client.connect()
        except UnixSocketConnectionException as exc:
            if isinstance(exc.__cause__, (FileNotFoundError, ConnectionRefusedError)):
                raise DockerRuntimeUnavailable(str(exc)) from exc
            raise
        try:
            LOGGER.debug("Calling Docker runtime: method=%s", method)
            response = client.send(module_name=DOCKER_RUNTIME_MODULE, method=method, kwargs=kwargs)
        finally:
            client.close()
        if not response.successful:
            raise DockerRuntimeError(response.error)
        return response.result

    def refresh(self) -> dict[str, Any]:
        return self._call("refresh")

    def status(self) -> dict[str, Any]:
        return self._call("status")

    def run(self, recreate: bool = False, health_timeout: int | None = None) -> dict[str, Any]:
        return self._call("run", recreate=recreate, health_timeout=health_timeout)

    def stop(self, timeout: int | None = None) -> dict[str, Any]:
        return self._call("stop", timeout=timeout)

    def remove(self, timeout: int | None = None) -> dict[str, Any]:
        return self._call("remove", timeout=timeout)
