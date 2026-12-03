from __future__ import annotations

from .docker_facade import DockerFacade
from .module_creater import ModuleCreator


class DockerManager(DockerFacade):
    """Entry point of the Docker stack: DockerManager() returns a wired DockerFacade."""

    def __new__(cls) -> DockerFacade:
        creator = ModuleCreator()
        return DockerFacade(
            candidates=creator.candidates,
            compose=creator.compose,
            stack_manager=creator.stack_manager,
            docker_units_service=creator.docker_units_service
        )
