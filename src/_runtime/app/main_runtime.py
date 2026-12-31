"""Shared resident runtime with a local JSON-over-Unix-socket API."""

from __future__ import annotations

from lib.configuration import Configuration
from lib.runtime import AbstractRuntimeGate, Runtime, RuntimeSettings

from . import InstanceManager
from . import RuntimeDispatcher


class MainRuntime:
    """Serve the instances of InstanceManager on SYSTEM_AGENT_RUNTIME_SOCKET.

    RuntimeDispatcher owns the worker threads; the socket lifecycle is
    lib.runtime.Runtime.
    """

    def __init__(
        self,
        instance_manager: InstanceManager,
        configuration: Configuration,
        gate: AbstractRuntimeGate | None = None,
    ) -> None:
        self._runtime = Runtime(
            RuntimeSettings.from_configuration(configuration, "SYSTEM_AGENT_RUNTIME_SOCKET"),
            RuntimeDispatcher(instance_manager),
            gate=gate,
        )

    def run(self) -> None:
        """Block in the current process until SIGTERM, SIGINT or stop()."""
        self._runtime.run()

    def stop(self) -> None:
        self._runtime.stop()
