from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from .command import Command

if TYPE_CHECKING:
    from ..services.docker_service import DockerService


class DockerRefreshCommand(Command):
    """Reload the compose file, rescan Docker and return the status."""

    name: ClassVar[str] = "docker_refresh"

    def __init__(self, docker_service: DockerService) -> None:
        self._docker_service = docker_service

    def execute(self, flags: dict[str, Any]) -> dict[str, Any]:
        return self._docker_service.refresh()
