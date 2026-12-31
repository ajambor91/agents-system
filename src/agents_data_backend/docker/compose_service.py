from __future__ import annotations

from pathlib import Path

from .compose_state import ComposeState
from .enums import UnitKind
from .interfaces import (
    ComposeStateService,
    CandidatesApi,
    ComposeInternal,
)
from .models import StatePlan
from .volumes_service import VolumesService
from .networks_service import NetworksService
from .containers_service import ContainersService


class ComposeService(ComposeStateService, ComposeInternal):
    _compose_state: ComposeState | None = None
    _candidates_service: CandidatesApi | None = None
    _networks_service: NetworksService | None = None
    _containers_service: ContainersService | None = None
    _volumes_service: VolumesService | None = None

    def initialize(self, **kwargs):
        path = kwargs.get('path')
        variables = kwargs.get('variables') or {}
        candidates = kwargs.get('candidates_service')
        networks_service = kwargs.get('networks_service')
        volumes_service = kwargs.get('volumes_service')
        containers_service = kwargs.get('containers_service')
        if (
            not isinstance(path, (str, Path))
            or not isinstance(candidates, CandidatesApi)
            or not isinstance(networks_service, NetworksService)
            or not isinstance(volumes_service, VolumesService)
            or not isinstance(containers_service, ContainersService)
        ):
            raise TypeError("Invalid docker_compose file path, ContainersService, NetworksService, VolumesService or CandidatesApi")
        self._compose_state = ComposeState.createState(Path(path).resolve(), variables)
        self._candidates_service = candidates
        self._networks_service = networks_service
        self._containers_service = containers_service
        self._volumes_service = volumes_service

    @property
    def compose_state(self) -> ComposeState:
        return self._compose_state_internal

    @property
    def _compose_state_internal(self) -> ComposeState:
        if not isinstance(self._compose_state, ComposeState):
            raise RuntimeError("Compose state not initialized")
        return self._compose_state

    def refresh(self) -> None:
        self._compose_state_internal.refresh()

    def check_current_state(self) -> StatePlan:
        """Compare the compose file with the candidates found in Docker."""
        compose_data = self._compose_state_internal.compose_data
        checks = {
            UnitKind.VOLUME: self._volumes_service.check_volumes_state(
                compose_data.volumes, self._candidates_service
            ),
            UnitKind.NETWORK: self._networks_service.check_networks_state(
                compose_data.networks, self._candidates_service
            ),
            UnitKind.IMAGE: self._containers_service.check_images_state(
                compose_data.services, self._candidates_service
            ),
            UnitKind.CONTAINER: self._containers_service.check_containers_state(
                compose_data.services, self._candidates_service
            ),
        }

        plan = StatePlan()
        for kind, result in checks.items():
            plan.to_create[kind] = result['to_create']
            plan.to_check[kind] = result['to_check']
        return plan
