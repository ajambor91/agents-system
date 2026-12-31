"""Docker root runtime process, built from lib.runtime."""
from __future__ import annotations

from lib.configuration import Configuration
from lib.runtime import AbstractRuntimeGate, Runtime as LibRuntime, RuntimeSettings

from ..app.application import DataBackendApplication

RUNTIME_NAME = "agents_data_backend"


class Runtime:
    """Serve the whole agents_data_backend application as root.

    Socket: SYSTEM_DOCKER_RUNTIME_SOCKET, group USER_GROUP, mode 0660. asystem
    sends execute/help here for modules with "runtime": ["agents_data_backend"].
    """

    _configuration: Configuration
    _application: DataBackendApplication
    _runtime: LibRuntime

    def __init__(self, configuration: Configuration, app: DataBackendApplication, gate: AbstractRuntimeGate | None = None):
        self._configuration = configuration
        self._application = app
        self._runtime = LibRuntime.for_application(
            app,
            RuntimeSettings.for_runtime(configuration, RUNTIME_NAME, share_with_user_group=True),
            gate=gate,
            thread_name="docker-runtime",
        )

    def run(self) -> None:
        """Block in the current process until SIGTERM, SIGINT or stop()."""
        self._runtime.run()

    def stop(self) -> None:
        self._runtime.stop()
