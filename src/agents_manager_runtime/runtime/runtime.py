"""Root runtime of Agents Manager, built from lib.runtime."""
from __future__ import annotations

import logging

from lib.configuration import Configuration
from lib.runtime import Runtime as LibRuntime, RuntimeSettings

from ..app import Application
from .socket import Socket

LOGGER = logging.getLogger(__name__)


class Runtime:
    """Serve Application on SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET (group USER_GROUP, 0660).

    Before serving it connects to the shared runtime and, once its own socket
    is bound, calls agents_manager.connect_agents_runtime there.
    """

    _configuration: Configuration
    _application: Application
    _socket_client: Socket
    _runtime: LibRuntime

    def __init__(self, configuration: Configuration, app: Application):
        self._application = app
        self._configuration = configuration
        self._socket_client = Socket(config=configuration)
        self._runtime = LibRuntime.for_application(
            app,
            RuntimeSettings.from_configuration(
                configuration,
                "SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET",
                share_with_user_group=True,
            ),
            on_started=self._socket_client.send,
            thread_name="agent-manager-runtime",
        )

    def run(self) -> None:
        """Block in the current process until SIGTERM, SIGINT or stop()."""
        self._socket_client.connect()
        self._runtime.run()

    def stop(self) -> None:
        self._runtime.stop()
