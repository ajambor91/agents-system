"""Narrow Docker API served by the root Docker runtime."""
from __future__ import annotations

import logging
from typing import Any

from ..docker import DockerManager
from ..docker.interfaces import DockerManager as DockerManagerApi


LOGGER = logging.getLogger(__name__)


class DockerRuntimeApi:
    """Expose only the DockerManager operations through the root socket.

    The runtime dispatcher resolves any public attribute, so this class has no
    public members other than the five stack operations. The DockerManager is
    created on first use: a stopped Docker daemon fails a request, not the
    runtime start.
    """

    def __init__(self) -> None:
        self.__docker_manager: DockerManagerApi | None = None

    def _manager(self) -> DockerManagerApi:
        if self.__docker_manager is None:
            LOGGER.info("Creating DockerManager in the Docker runtime")
            self.__docker_manager = DockerManager()
        return self.__docker_manager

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
