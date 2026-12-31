from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from .command import Command

if TYPE_CHECKING:
    from ..services.docker_service import DockerService


class DockerUpCommand(Command):
    """Create missing units and start stopped ones; recreate drifted ones on request."""

    name: ClassVar[str] = "docker_up"

    def __init__(self, docker_service: DockerService) -> None:
        self._docker_service = docker_service

    def execute(self, flags: dict[str, Any]) -> dict[str, Any]:
        return self._docker_service.run(
            recreate=self.bool_flag(flags, "recreate"),
            health_timeout=self.int_flag(flags, "health_timeout"),
        )
