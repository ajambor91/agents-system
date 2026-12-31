from __future__ import annotations

from typing import Any

from .interfaces import (
    DockerManager, CandidatesApi, ComposeApi, DockerUnitsApi, StackManagerApi
)


class DockerFacade(DockerManager):

    _candidates: CandidatesApi
    _compose: ComposeApi
    _stack_manager: StackManagerApi
    _docker_units_service: DockerUnitsApi

    def __init__(self,
                candidates: CandidatesApi,
                compose: ComposeApi,
                stack_manager: StackManagerApi,
                docker_units_service: DockerUnitsApi
                ):
        self._candidates = candidates
        self._compose = compose
        self._stack_manager = stack_manager
        self._docker_units_service = docker_units_service

    def refresh(self) -> dict[str, Any]:
        self._stack_manager.refresh()
        return self._stack_manager.status()

    def status(self) -> dict[str, Any]:
        return self._stack_manager.status()

    def run(self, recreate: bool = False, health_timeout: int | None = None) -> dict[str, Any]:
        return self._stack_manager.run(recreate=recreate, health_timeout=health_timeout)

    def stop(self, timeout: int | None = None) -> dict[str, Any]:
        return self._stack_manager.stop(timeout=timeout)

    def restart(self, services: list[str] | None = None, timeout: int | None = None,
                health_timeout: int | None = None) -> dict[str, Any]:
        return self._stack_manager.restart(services=services, timeout=timeout, health_timeout=health_timeout)

    def remove(self, timeout: int | None = None) -> dict[str, Any]:
        return self._stack_manager.remove(timeout=timeout)
