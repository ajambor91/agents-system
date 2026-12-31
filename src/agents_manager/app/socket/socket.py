from __future__ import annotations
import logging
from typing import Any
from lib.runtime import current_caller
from lib.unix_socket import SocketClient, SocketClientBuilder, SocketConfiguration
from lib.unix_socket.exceptions.connection import UnixSocketConnectionException
from lib.unix_socket.exceptions.timeout import UnixSocketTimeoutException
from lib.configuration import Configuration

LOGGER = logging.getLogger(__name__)


class AgentsRuntimeUnavailable(ConnectionError):
    """The Agents Manager runtime socket is missing or refuses connections."""


class Socket:
    """Client of the Agents Manager runtime: one connection per request.

    Inside the shared runtime each request carries a sealed attestation of who
    asked for it, so the manager judges that account and not the shared runtime.

    The runtime closes a connection idle for IDLE_TIMEOUT_SECONDS (15 s), and
    either side can restart at any time, so no connection is kept between
    requests. Each request gets its own client, which also keeps concurrent
    requests of the shared runtime apart. A request is never re-sent after a
    transport error: the runtime operations mutate the host.
    """

    RUNTIME_NAME = "agents_manager_runtime"

    _configuration: Configuration
    _socket_configuration: SocketConfiguration

    def __init__(self, config: Configuration):
        self._configuration = config
        settings = type(self._configuration)
        self._socket_configuration = SocketConfiguration(
            socket_path=settings.SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET,
            maximum_response_bytes=int(settings.MAX_MESSAGE_BYTES_BASE) * int(settings.MAX_MESSAGE_BYTES_MULTIPLIER),
            connect_timeout=10,
            request_timeout=30,
        )

    @property
    def available(self) -> bool:
        """Whether the runtime socket exists; says nothing about its health."""
        return self._new_client().socket_exists()

    def send(self, method_name: str, kwargs: dict[str, Any], timeout: float | None = None):
        """timeout overrides the 30 s request timeout for long operations (agent turns, installs)."""
        client = self._new_client()
        path = self._socket_configuration.socket_path
        if not client.socket_exists():
            raise AgentsRuntimeUnavailable(f"Agents Manager runtime nie działa: brak socketu {path}")
        try:
            client.connect()
        except (UnixSocketConnectionException, UnixSocketTimeoutException) as exc:
            raise AgentsRuntimeUnavailable(f"Agents Manager runtime nie przyjmuje połączeń ({path}): {exc}") from exc
        try:
            return client.send(method=method_name, kwargs=kwargs, timeout=timeout, metadata=self._metadata(method_name, kwargs))
        finally:
            client.close()

    def _metadata(self, method_name: str, kwargs: dict[str, Any]) -> dict[str, Any]:
        caller = current_caller()
        if caller is None:  # the console runs the module itself: the kernel names the caller
            return {}
        return caller.metadata_for(self.RUNTIME_NAME, SocketClient.payload_of(None, method_name, kwargs))

    def _new_client(self) -> SocketClient:
        return SocketClientBuilder().create(self._socket_configuration).get()
