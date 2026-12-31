from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from .command import Command

if TYPE_CHECKING:
    from ..services.docker_service import DockerService


class DockerRestartCommand(Command):
    """Restart the containers managed by this stack, or only the given compose services."""

    name: ClassVar[str] = "docker_restart"

    def __init__(self, docker_service: DockerService) -> None:
        self._docker_service = docker_service

    def execute(self, flags: dict[str, Any]) -> dict[str, Any]:
        return self._docker_service.restart(
            services=self.list_flag(flags, "service"),
            timeout=self.int_flag(flags, "timeout"),
            health_timeout=self.int_flag(flags, "health_timeout"),
        )
