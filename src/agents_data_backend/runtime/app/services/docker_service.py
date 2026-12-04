"""Docker stack operations of the root runtime application."""
from __future__ import annotations

import logging
from typing import Any

from ....docker import DockerManager
from ....docker.interfaces import DockerManager as DockerManagerApi


LOGGER = logging.getLogger(__name__)


class DockerService:
    """Run DockerManager operations; the manager is created on first use.

    A stopped Docker daemon fails a request, not the runtime start.
    """

    _docker_manager: DockerManagerApi | None

    def __init__(self) -> None:
        self._docker_manager = None

    def _manager(self) -> DockerManagerApi:
        if self._docker_manager is None:
            LOGGER.info("Creating DockerManager in the Docker runtime")
            self._docker_manager = DockerManager()
        return self._docker_manager

    def refresh(self) -> dict[str, Any]:
        return self._manager().refresh()

    def status(self) -> dict[str, Any]:
        return self._manager().status()

    def run(self, recreate: bool = False, health_timeout: int | None = None) -> dict[str, Any]:
        return self._manager().run(recreate=recreate, health_timeout=health_timeout)

    def stop(self, timeout: int | None = None) -> dict[str, Any]:
        return self._manager().stop(timeout=timeout)

    def remove(self, timeout: int | None = None) -> dict[str, Any]:
        return self._manager().remove(timeout=timeout)
