"""Docker root runtime process, built from lib.runtime."""
from __future__ import annotations

from lib.configuration import Configuration
from lib.runtime import Runtime as LibRuntime, RuntimeSettings

from ..app import Application


class Runtime:
    """Serve Application on SYSTEM_DOCKER_RUNTIME_SOCKET (group USER_GROUP, 0660)."""

    _configuration: Configuration
    _application: Application
    _runtime: LibRuntime

    def __init__(self, configuration: Configuration, app: Application):
        self._configuration = configuration
        self._application = app
        self._runtime = LibRuntime.for_application(
            app,
            RuntimeSettings.from_configuration(
                configuration,
                "SYSTEM_DOCKER_RUNTIME_SOCKET",
                share_with_user_group=True,
            ),
            thread_name="docker-runtime",
        )

    def run(self) -> None:
        """Block in the current process until SIGTERM, SIGINT or stop()."""
        self._runtime.run()

    def stop(self) -> None:
        self._runtime.stop()
