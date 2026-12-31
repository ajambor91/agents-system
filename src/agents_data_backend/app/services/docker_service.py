"""Application-side access to the Docker stack."""
from __future__ import annotations

import logging
from typing import Any

from lib.configuration import Configuration

from ...docker import DockerManager, Transport
from ...docker.interfaces import DockerManager as DockerManagerApi


LOGGER = logging.getLogger(__name__)


class DockerService:
    """Create the DockerManager on first use.

    The resident runtime builds every module at start; an unavailable Docker
    daemon must fail a command, not the runtime.
    """

    _docker_manager: DockerManagerApi | None

    def __init__(self, configuration: Configuration) -> None:
        Transport.set_configuration(configuration)
        self._docker_manager = None

    @property
    def _manager(self) -> DockerManagerApi:
        if self._docker_manager is None:
            LOGGER.debug("Creating DockerManager")
            self._docker_manager = DockerManager()
        return self._docker_manager

    def refresh(self) -> dict[str, Any]:
        return self._manager.refresh()

    def status(self) -> dict[str, Any]:
        return self._manager.status()

    def run(self, recreate: bool = False, health_timeout: int | None = None) -> dict[str, Any]:
        return self._manager.run(recreate=recreate, health_timeout=health_timeout)

    def stop(self, timeout: int | None = None) -> dict[str, Any]:
        return self._manager.stop(timeout=timeout)

    def restart(self, services: list[str] | None = None, timeout: int | None = None,
                health_timeout: int | None = None) -> dict[str, Any]:
        return self._manager.restart(services=services, timeout=timeout, health_timeout=health_timeout)

    def remove(self, timeout: int | None = None) -> dict[str, Any]:
        return self._manager.remove(timeout=timeout)
