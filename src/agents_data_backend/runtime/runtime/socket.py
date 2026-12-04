from __future__ import annotations

import time

from lib.configuration import Configuration
from lib.unix_socket import SocketClient, SocketClientBuilder, SocketConfiguration
from lib.unix_socket.exceptions.connection import UnixSocketConnectionException


class Socket:
    """Announce the Docker runtime to agents_data_backend in the shared runtime.

    Like agents_manager_runtime's Socket: after this runtime binds its socket,
    it calls agents_data_backend.connect_docker_runtime there.
    """

    _AGENTS_DATA_BACKEND = 'agents_data_backend'
    _METHOD_CONNECT = 'connect_docker_runtime'
    _CONNECTION_RETRIES = 10
    _RETRY_DELAY_SECONDS = 1
    _configuration: Configuration
    _socket: SocketClient
    _can_connect: bool

    @property
    def connected(self) -> bool:
        return self._can_connect and self._socket.is_connected

    def __init__(self, config: Configuration):
        self._configuration = config
        self._can_connect = False
        settings = type(config)
        socket_configuration = SocketConfiguration(
            socket_path=settings.SYSTEM_AGENT_RUNTIME_SOCKET,
            maximum_response_bytes=int(settings.MAX_MESSAGE_BYTES_BASE) * int(settings.MAX_MESSAGE_BYTES_MULTIPLIER),
            connect_timeout=10,
            request_timeout=30,
        )
        self._socket = SocketClientBuilder().create(socket_configuration).get()

    def connect(self) -> bool:
        self._can_connect = True
        for attempt in range(self._CONNECTION_RETRIES + 1):
            if self.connected:
                return True
            if self._socket.socket_exists():
                try:
                    self._socket.connect()
                    continue
                except UnixSocketConnectionException as exc:
                    if not isinstance(exc.__cause__, (FileNotFoundError, ConnectionRefusedError)):
                        raise
            time.sleep(self._RETRY_DELAY_SECONDS)
        if not self.connected:
            raise Exception("Could not connect to the shared runtime")
        return True

    def send(self):
        if self.connected:
            try:
                return self._socket.send(module_name=self._AGENTS_DATA_BACKEND, method=self._METHOD_CONNECT)
            finally:
                self._socket.close()
        raise Exception("Socket not connected")
