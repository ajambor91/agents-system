from __future__ import annotations

import logging
from typing import Any

from lib.configuration import Configuration
from lib.unix_socket import SocketClient, SocketClientBuilder, SocketConfiguration
from lib.unix_socket.models import Response

LOGGER = logging.getLogger(__name__)


class Socket:
    """Connection to the Docker root runtime (agents-system-docker.service).

    Like agents_manager's Socket. Each send opens its own connection: the
    runtime closes a connection idle for 15 s, and docker_up may take longer
    between two calls.
    """

    _CONNECT_TIMEOUT = 10
    # docker_up may build images and wait for healthchecks.
    _REQUEST_TIMEOUT = 1800

    _configuration: Configuration
    _socket_configuration: SocketConfiguration
    _runtime_announced: bool

    def __init__(self, config: Configuration):
        self._configuration = config
        self._runtime_announced = False
        settings = type(config)
        self._socket_configuration = SocketConfiguration(
            socket_path=settings.SYSTEM_DOCKER_RUNTIME_SOCKET,
            maximum_response_bytes=int(settings.MAX_MESSAGE_BYTES_BASE) * int(settings.MAX_MESSAGE_BYTES_MULTIPLIER),
            connect_timeout=self._CONNECT_TIMEOUT,
            request_timeout=self._REQUEST_TIMEOUT,
        )

    @property
    def connected(self) -> bool:
        """The Docker runtime announced itself, or its socket exists."""
        return self._runtime_announced or self._client().socket_exists()

    def _client(self) -> SocketClient:
        return SocketClientBuilder().create(self._socket_configuration).get()

    def connect(self) -> None:
        """Called when the Docker runtime announces itself (connect_docker_runtime)."""
        if not self._client().socket_exists():
            raise Exception(f"Docker runtime socket not found: {self._socket_configuration.socket_path}")
        self._runtime_announced = True

    def send(self, method_name: str, kwargs: dict[str, Any]) -> Response:
        client = self._client()
        if not client.socket_exists():
            raise Exception(f"Docker runtime is not running: {self._socket_configuration.socket_path}")
        client.connect()
        try:
            LOGGER.debug("Sending Docker runtime request: method=%s", method_name)
            return client.send(method=method_name, kwargs=kwargs)
        finally:
            client.close()
