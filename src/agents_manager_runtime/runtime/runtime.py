"""Root runtime of Agents Manager, built from lib.runtime."""
from __future__ import annotations

from lib.configuration import Configuration
from lib.runtime import AbstractRuntimeGate, Runtime as LibRuntime, RuntimeSettings

from ..app import Application


class Runtime:
    """Serve Application on SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET (group USER_GROUP, 0660).

    Requests run concurrently (MAX_WORKERS); ActivityService refuses the ones
    that would collide.
    """

    MAX_WORKERS = 16

    _configuration: Configuration
    _application: Application
    _runtime: LibRuntime

    def __init__(self, configuration: Configuration, app: Application, gate: AbstractRuntimeGate | None = None):
        self._application = app
        self._configuration = configuration
        self._runtime = LibRuntime.for_application(
            app,
            RuntimeSettings.from_configuration(
                configuration,
                "SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET",
                share_with_user_group=True,
            ),
            gate=gate,
            thread_name="agent-manager-runtime",
            max_workers=self.MAX_WORKERS,
        )

    def run(self) -> None:
        """Block in the current process until SIGTERM, SIGINT or stop()."""
        self._runtime.run()

    def stop(self) -> None:
        self._runtime.stop()
