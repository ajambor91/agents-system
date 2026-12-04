"""Application-side access to the Docker stack."""
from __future__ import annotations

import logging
from typing import Any, Callable

from lib.configuration import Configuration

from ...docker import DockerManager, Transport
from ...docker.interfaces import DockerManager as DockerManagerApi
from .docker_runtime_client import DockerRuntimeClient, DockerRuntimeUnavailable


LOGGER = logging.getLogger(__name__)


class DockerService:
    """Run Docker operations in the root Docker runtime.

    Docker needs root, so the root runtime is the default path. A local,
    in-process DockerManager is used only when that runtime cannot be reached
    before a request is sent (for example in development, by a user in the
    docker group). It is created on first use: an unavailable Docker daemon
    must fail a command, not the runtime.
    """

    _runtime_client: DockerRuntimeClient
    _local_manager: DockerManagerApi | None

    def __init__(self, configuration: Configuration) -> None:
        Transport.set_configuration(configuration)
        self._runtime_client = DockerRuntimeClient(configuration)
        self._local_manager = None

    def _local(self) -> DockerManagerApi:
        if self._local_manager is None:
            LOGGER.debug("Creating local DockerManager")
            self._local_manager = DockerManager()
        return self._local_manager

    def _call(self, operation: Callable[[DockerManagerApi], dict[str, Any]]) -> dict[str, Any]:
        try:
            return operation(self._runtime_client)
        except DockerRuntimeUnavailable as exc:
            LOGGER.warning("Docker runtime unavailable, using local DockerManager: %s", exc)
        return operation(self._local())

    def refresh(self) -> dict[str, Any]:
        return self._call(lambda manager: manager.refresh())

    def status(self) -> dict[str, Any]:
        return self._call(lambda manager: manager.status())

    def run(self, recreate: bool = False, health_timeout: int | None = None) -> dict[str, Any]:
        return self._call(lambda manager: manager.run(recreate=recreate, health_timeout=health_timeout))

    def stop(self, timeout: int | None = None) -> dict[str, Any]:
        return self._call(lambda manager: manager.stop(timeout=timeout))

    def remove(self, timeout: int | None = None) -> dict[str, Any]:
        return self._call(lambda manager: manager.remove(timeout=timeout))
