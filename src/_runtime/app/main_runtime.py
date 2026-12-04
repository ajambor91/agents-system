"""Shared resident runtime with a local JSON-over-Unix-socket API.

The runtime owns access to managed application instances.
Only explicitly registered methods can be invoked through the socket.
"""

from __future__ import annotations

import logging
from typing import Any

from lib.configuration import Configuration
from lib.runtime import Request, Runtime, RuntimeSettings

from . import InstanceManager
from . import RuntimeDispatcher


LOGGER = logging.getLogger(__name__)


class MainRuntime:
    """
    Runtime for managed application instances.

    InstanceManager is the source of truth for available
    application/service instances.

    RuntimeDispatcher owns execution threads; the socket lifecycle is
    lib.runtime.Runtime.
    """

    configuration: Configuration = None

    def __init__(
        self,
        instance_manager: InstanceManager,
        configuration: Configuration,
    ) -> None:
        self._instance_manager = instance_manager
        self.configuration = configuration
        self._dispatcher = RuntimeDispatcher(self._instance_manager)
        self._runtime = Runtime(
            RuntimeSettings.from_configuration(configuration, "SYSTEM_AGENT_RUNTIME_SOCKET"),
            self._dispatcher,
        )
        self.MAX_MESSAGE_BYTES = self._runtime.settings.max_message_bytes
        self._socket_path = self._runtime.settings.socket_path

    def get_service(
        self,
        name: str,
    ) -> object:
        """
        Return the actual managed instance.
        """

        return (
            self._instance_manager
            .get(name)
            .instance
        )

    def register_action(
        self,
        service_name: str,
        method_name: str,
    ) -> None:
        """
        Expose a managed instance method to the runtime API.
        """

        LOGGER.debug('Starting main_runtime.register_action method_name=%s', method_name)
        self._dispatcher.register_action(
            service_name,
            method_name,
        )

    def register_actions(
        self,
        service_name: str,
        methods: list[str],
    ) -> None:

        self._dispatcher.register_actions(
            service_name,
            methods,
        )

    def refresh_services(
        self,
    ) -> None:
        """
        Synchronize runtime execution threads
        with InstanceManager.
        """

        LOGGER.debug('Starting main_runtime.refresh_services')
        self._dispatcher.refresh_instances()

    def dispatch(
        self,
        request: Request,
    ) -> Any:
        """
        Dispatch request through RuntimeDispatcher.
        """

        return self._runtime.dispatch(request)

    def run(self) -> None:
        """
        Block in the current process until SIGTERM,
        SIGINT or stop().
        """

        self._runtime.run()

    def stop(self) -> None:
        self._runtime.stop()
