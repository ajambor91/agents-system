from __future__ import annotations

import logging
from typing import Any

import docker

from .constants import COMPOSE_FILE_NAME, DOCKER_FILES_DIR
from .enums import LabelStatus, UnitKind
from .interfaces import (
    StackManagerApi,
    Initializer,
    CandidatesApi,
    ComposeApi,
    DeployApi,
    DockerUnitsApi,
    MonitorApi,
)
from .models import StatePlan


LOGGER = logging.getLogger(__name__)


class StackManager(StackManagerApi, Initializer):
    """Keep Docker in the state described by the compose file.

    Every operation follows the same flow: candidates -> compose check -> action.
    """

    _docker_client: docker.DockerClient
    _compose_service: ComposeApi | None = None
    _candidates_service: CandidatesApi | None = None
    _docker_units_service: DockerUnitsApi | None = None
    _deploy_service: DeployApi | None = None
    _monitor_service: MonitorApi | None = None

    def __init__(self):
        self._docker_client = docker.from_env()

    def initialize(self, **kwargs):
        compose_service = kwargs.get('compose_service')
        candidates_service = kwargs.get('candidates_service')
        docker_units_service = kwargs.get('docker_units_service')
        deploy_service = kwargs.get('deploy_service')
        monitor_service = kwargs.get('monitor_service')
        if (
            not isinstance(candidates_service, CandidatesApi)
            or not isinstance(compose_service, ComposeApi)
            or not isinstance(docker_units_service, DockerUnitsApi)
            or not isinstance(deploy_service, DeployApi)
            or not isinstance(monitor_service, MonitorApi)
        ):
            raise TypeError("Invalid CandidatesApi, ComposeApi, DockerUnitsApi, DeployApi or MonitorApi when initializing StackManager")

        self._docker_units_service = docker_units_service
        self._candidates_service = candidates_service
        self._compose_service = compose_service
        self._deploy_service = deploy_service
        self._monitor_service = monitor_service

    @property
    def docker_compose_file(self) -> str:
        return str(DOCKER_FILES_DIR / COMPOSE_FILE_NAME)

    @property
    def docker_client(self) -> docker.DockerClient:
        return self._docker_client

    # ============================
    # STATE
    # ============================

    def refresh(self) -> None:
        """Reload the compose file and rescan Docker."""
        self._compose_service.refresh()
        self._candidates_service.refresh()

    def _plan(self) -> StatePlan:
        self._candidates_service.refresh()
        return self._compose_service.check_current_state()

    def status(self) -> dict[str, Any]:
        """What is missing or foreign, and how healthy our containers are."""
        self.refresh()
        plan = self._compose_service.check_current_state()
        return {
            "compose_file": self.docker_compose_file,
            "plan": plan.to_dict(),
            "retired": self._deploy_service.retired_containers(),
            "health": self._monitor_service.check(plan).to_dict(),
        }

    # ============================
    # ACTIONS
    # ============================

    def run(self, recreate: bool = False, health_timeout: int | None = None) -> dict[str, Any]:
        """Bring Docker to the compose state; safe to call repeatedly (self-healing)."""
        self.refresh()
        plan = self._compose_service.check_current_state()
        LOGGER.info("Reconciling stack: conflicts=%s drifted=%s", len(plan.conflicts), len(plan.drifted))

        removed = self._deploy_service.remove_retired() if recreate else []
        created = self._deploy_service.create_missing(plan)
        plan = self._plan()

        recreated: list[str] = []
        if recreate:
            for kind in (UnitKind.IMAGE, UnitKind.CONTAINER):
                for unit in plan.checked(kind, LabelStatus.DRIFTED):
                    name = self._deploy_service.recreate(unit)
                    if name is not None:
                        recreated.append(name)
            plan = self._plan()

        start = self._deploy_service.start_containers(plan, health_timeout=health_timeout)
        plan = self._plan()

        return {
            "created": {kind.value: names for kind, names in created.items()},
            "recreated": recreated,
            "removed": removed,
            "started": start["started"],
            "failed": start["failed"],
            "drifted": [unit.to_dict() for unit in plan.drifted],
            "conflicts": [unit.to_dict() for unit in plan.conflicts],
            "retired": self._deploy_service.retired_containers(),
            "health": self._monitor_service.check(plan).to_dict(),
        }

    def stop(self, timeout: int | None = None) -> dict[str, Any]:
        """Stop our containers in reverse dependency order."""
        self.refresh()
        plan = self._compose_service.check_current_state()
        return {"stopped": [*self._deploy_service.stop_containers(plan, timeout=timeout), *self._deploy_service.stop_retired(timeout)]}

    def restart(self, services: list[str] | None = None, timeout: int | None = None,
                health_timeout: int | None = None) -> dict[str, Any]:
        """Restart our containers, or only the given compose services; creates nothing."""
        self.refresh()
        plan = self._compose_service.check_current_state()
        result = self._deploy_service.restart_containers(
            plan, services=services, timeout=timeout, health_timeout=health_timeout
        )
        return {**result, "health": self._monitor_service.check(self._plan()).to_dict()}

    def remove(self, timeout: int | None = None) -> dict[str, Any]:
        """Stop and remove our containers and networks; volumes and images are kept."""
        stopped = self.stop(timeout=timeout)["stopped"]
        plan = self._plan()
        removed_containers = [*self._deploy_service.remove_containers(plan), *self._deploy_service.remove_retired(timeout)]
        plan = self._plan()
        removed_networks = self._deploy_service.remove_networks(plan)
        return {
            "stopped": stopped,
            "removed": {
                UnitKind.CONTAINER.value: removed_containers,
                UnitKind.NETWORK.value: removed_networks,
            },
        }
