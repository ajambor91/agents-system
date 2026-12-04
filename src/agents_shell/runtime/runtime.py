"""Shell root runtime process, built from lib.runtime."""
from __future__ import annotations

from lib.configuration import Configuration
from lib.runtime import Runtime as LibRuntime, RuntimeSettings

from ..app.application import ShellApplication

RUNTIME_NAME = "agents_shell"


class Runtime:
    """Serve the agents_shell application as root.

    Socket: SYSTEM_SHELL_RUNTIME_SOCKET, group USER_GROUP, mode 0660. Requests
    run concurrently (MAX_WORKERS), and the dispatcher passes each caller's
    SO_PEERCRED as _runtime, so a command runs as the user who sent it.
    """

    MAX_WORKERS = 8

    _configuration: Configuration
    _application: ShellApplication
    _runtime: LibRuntime

    def __init__(self, configuration: Configuration, app: ShellApplication):
        self._configuration = configuration
        self._application = app
        self._runtime = LibRuntime.for_application(
            app,
            RuntimeSettings.for_runtime(configuration, RUNTIME_NAME, share_with_user_group=True),
            thread_name="shell-runtime",
            max_workers=self.MAX_WORKERS,
            runtime_context=True,
        )

    def run(self) -> None:
        """Block in the current process until SIGTERM, SIGINT or stop()."""
        self._runtime.run()

    def stop(self) -> None:
        self._runtime.stop()
