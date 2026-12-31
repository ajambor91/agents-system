from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from .command import Command

if TYPE_CHECKING:
    from ..services.docker_service import DockerService


class DockerRemoveCommand(Command):
    """Remove managed containers and networks; volumes and images stay. Requires --force."""

    name: ClassVar[str] = "docker_remove"

    def __init__(self, docker_service: DockerService) -> None:
        self._docker_service = docker_service

    def execute(self, flags: dict[str, Any]) -> dict[str, Any]:
        if not self.bool_flag(flags, "force"):
            raise PermissionError("docker_remove removes containers and networks; confirm with --force")
        return self._docker_service.remove(timeout=self.int_flag(flags, "timeout"))
