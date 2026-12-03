from __future__ import annotations

from typing import Any, ClassVar

from ..services.docker_service import DockerService
from .command import Command


class DockerStopCommand(Command):
    """Stop the containers managed by this stack."""

    name: ClassVar[str] = "docker_stop"

    def __init__(self, docker_service: DockerService) -> None:
        self._docker_service = docker_service

    def execute(self, flags: dict[str, Any]) -> dict[str, Any]:
        return self._docker_service.stop(timeout=self.int_flag(flags, "timeout"))
