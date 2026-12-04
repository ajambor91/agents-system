"""Application served by the Docker root runtime."""
from __future__ import annotations

from typing import Any

from lib.configuration import Configuration

from ...docker import Transport
from .services import DockerService


class Application:
    """Public methods are the root runtime API: refresh, status, run, stop, remove.

    agents_data_backend (in the shared runtime) calls them over
    SYSTEM_DOCKER_RUNTIME_SOCKET; the Docker work goes through DockerService.
    """

    _configuration: Configuration
    _docker_service: DockerService

    def __init__(self, configuration: Configuration):
        self._configuration = configuration
        Transport.set_configuration(configuration)
        self._docker_service = DockerService()

    def refresh(self) -> dict[str, Any]:
        return self._docker_service.refresh()

    def status(self) -> dict[str, Any]:
        return self._docker_service.status()

    def run(self, recreate: bool = False, health_timeout: int | None = None) -> dict[str, Any]:
        return self._docker_service.run(recreate=recreate, health_timeout=health_timeout)

    def stop(self, timeout: int | None = None) -> dict[str, Any]:
        return self._docker_service.stop(timeout=timeout)

    def remove(self, timeout: int | None = None) -> dict[str, Any]:
        return self._docker_service.remove(timeout=timeout)
