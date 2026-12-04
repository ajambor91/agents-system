
from __future__ import annotations
import logging
import time
from typing import Any
from lib.unix_socket import SocketClient, SocketClientBuilder, SocketConfiguration
from lib.unix_socket.exceptions.connection import UnixSocketConnectionException
from lib.configuration import Configuration

LOGGER = logging.getLogger(__name__)


class Socket:
    _AGENTS_MANAGER = 'agents_manager'
    _METHOD_CONNECT = 'connect_agents_runtime'
    _CONNECTION_RETRIES = 10
    _TIMEOUT = 5
    _RETRY_DELAY_SECONDS = 0.5
    _configuration: Configuration
    _socket: SocketClient
    _can_connect: bool

    @property
    def connected(self) -> bool:
        return self._can_connect and self._socket.is_connected
    
    def __init__(self, config: Configuration):
          self._configuration = config
          self._can_connect = False
          self._initialize()


    def _initialize(self) -> None:
        settings = type(self._configuration)
        socket_configuration = SocketConfiguration(
            socket_path=settings.SYSTEM_AGENT_RUNTIME_SOCKET,
            maximum_response_bytes=int(settings.MAX_MESSAGE_BYTES_BASE) * int(settings.MAX_MESSAGE_BYTES_MULTIPLIER),
            connect_timeout = 10,
            request_timeout = 30,
        )
            
        self._socket = SocketClientBuilder().create(socket_configuration).get()

    def connect(self) -> bool:
        """Try to reach the shared runtime for the startup handshake; never blocks startup.

        The agents_manager module of the shared runtime opens its own
        connection per request, so the handshake is only a courtesy.
        """
        self._can_connect = True
        for attempt in range(1, self._CONNECTION_RETRIES + 1):
            if self.connected:
                return True
            if self._socket.socket_exists():
                try:
                    self._socket.connect()
                    continue
                except UnixSocketConnectionException as exc:
                    LOGGER.debug("Handshake connection attempt %s failed: %s", attempt, exc)
            time.sleep(self._RETRY_DELAY_SECONDS)
        if self.connected:
            return True
        LOGGER.warning("Shared runtime not reachable after %s attempts; skipping the handshake", self._CONNECTION_RETRIES)
        return False

    def send(self) -> None:
        """Handshake (on_started): call agents_manager.connect_agents_runtime once, then close."""
        if not self.connected:
            LOGGER.warning("Shared runtime not connected; agents_manager connects on its first request")
            return None
        try:
            return self._socket.send(module_name=self._AGENTS_MANAGER, method=self._METHOD_CONNECT)
        except Exception as exc:
            LOGGER.warning("Handshake with the shared runtime failed: %s", exc)
            return None
        finally:
            self._socket.close()
