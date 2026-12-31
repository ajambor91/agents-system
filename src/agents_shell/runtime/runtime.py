"""Shell root runtime process, built from lib.runtime."""
from __future__ import annotations

from lib.configuration import Configuration
from lib.runtime import AbstractRuntimeGate, Runtime as LibRuntime, RuntimeSettings

from ..app.application import ShellApplication

RUNTIME_NAME = "agents_shell"


class Runtime:
    """Serve the agents_shell application as root.

    Socket: SYSTEM_SHELL_RUNTIME_SOCKET, mode 0666, so every local account
    (agents included) can connect: the dispatcher passes each caller's
    SO_PEERCRED as _runtime and a command runs as the user who sent it, never
    with more rights. Requests run concurrently (MAX_WORKERS).
    """

    MAX_WORKERS = 8
    SOCKET_MODE = 0o666

    _configuration: Configuration
    _application: ShellApplication
    _runtime: LibRuntime

    def __init__(self, configuration: Configuration, app: ShellApplication, gate: AbstractRuntimeGate | None = None):
        self._configuration = configuration
        self._application = app
        self._runtime = LibRuntime.for_application(
            app,
            RuntimeSettings.for_runtime(configuration, RUNTIME_NAME, socket_mode=self.SOCKET_MODE),
            gate=gate,
            thread_name="shell-runtime",
            max_workers=self.MAX_WORKERS,
            runtime_context=True,
        )

    def run(self) -> None:
        """Block in the current process until SIGTERM, SIGINT or stop()."""
        self._runtime.run()

    def stop(self) -> None:
        self._runtime.stop()
