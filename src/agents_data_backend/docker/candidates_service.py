from __future__ import annotations

from lib.compose_loader import (
    ComposeData,
    VolumeDefinition as VolumeDefinitionYAML,
    Service as ServiceYAML,
    Network as NetworkYAML,
)

from .candidates_state import CandidatesState
from .helpers import UnitsHelper

from .models.container_candidate import ContainerCandidate
from .models.volume_candidate import VolumeCandidate
from .models.network_candidate import NetworkCandidate
from .models.image_candidate import ImageCandidate

from .interfaces import (
    CandidatesStateService,
    CandidatesInternal,
    ComposeStateService,
    DockerUnitsApi,
)


class CandidatesService(CandidatesStateService, CandidatesInternal):

    _docker_units: DockerUnitsApi | None = None
    _compose_service: ComposeStateService | None = None
    _candidates_state: CandidatesState

    def __init__(self):
        self._candidates_state = CandidatesState.createState()

    @property
    def candidates_state(self) -> CandidatesState:
        return self._candidates_state

    def initialize(self, **kwargs) -> None:
        docker_units = kwargs.get("docker_units")
        compose_service = kwargs.get("compose_service")

        if not isinstance(docker_units, DockerUnitsApi):
            raise TypeError("Invalid DockerUnitsApi")

        if not isinstance(compose_service, ComposeStateService):
            raise TypeError("Invalid ComposeStateService")

        self._docker_units = docker_units
        self._compose_service = compose_service

    @property
    def _compose_data(self) -> ComposeData:
        if self._compose_service is None or self._docker_units is None:
            raise RuntimeError("CandidatesService not initialized")
        return self._compose_service.compose_state.compose_data

    # ============================
    # STATE
    # ============================

    def create_existing_state(self) -> None:
        self.create_existing_containers()
        self.create_existing_volumes()
        self.create_existing_networks()
        self.create_existing_images()

    def refresh(self) -> None:
        """Rescan Docker for the units of the current compose state."""
        self._candidates_state.clear()
        self.create_existing_state()

    def get_existing_state(self) -> CandidatesState:
        return self._candidates_state

    # ============================
    # CONTAINERS
    # ============================

    def create_existing_containers(self) -> None:
        for service in self._compose_data.services.items():
            self.create_existing_container(service)

    def create_existing_container(
        self,
        service: tuple[str, ServiceYAML]
    ) -> None:

        candidate = self._docker_units.get_container(
            UnitsHelper.container_name(*service)
        )

        if candidate is None:
            return

        self._candidates_state.add_container(
            key=service[0],
            service=service[1],
            candidate=candidate
        )

    def get_existing_containers(
        self
    ) -> dict[str, ContainerCandidate]:
        return self._candidates_state.containers

    def get_existing_container(
        self,
        name: str
    ) -> ContainerCandidate | None:
        return self._candidates_state.get_container(name)

    # ============================
    # VOLUMES
    # ============================

    def create_existing_volumes(self) -> None:
        for volume in self._compose_data.volumes.items():
            self.create_existing_volume(volume)

    def create_existing_volume(
        self,
        volume: tuple[str, VolumeDefinitionYAML]
    ) -> None:

        candidate = self._docker_units.get_volume(
            UnitsHelper.volume_name(*volume)
        )

        if candidate is None:
            return

        self._candidates_state.add_volume(
            key=volume[0],
            volume=volume[1],
            candidate=candidate
        )

    def get_existing_volumes(
        self
    ) -> dict[str, VolumeCandidate]:
        return self._candidates_state.volumes

    def get_existing_volume(
        self,
        name: str
    ) -> VolumeCandidate | None:
        return self._candidates_state.get_volume(name)

    # ============================
    # NETWORKS
    # ============================

    def create_existing_networks(self) -> None:
        for network in self._compose_data.networks.items():
            self.create_existing_network(network)

    def create_existing_network(
        self,
        network: tuple[str, NetworkYAML]
    ) -> None:

        candidate = self._docker_units.get_network(
            UnitsHelper.network_name(*network)
        )

        if candidate is None:
            return

        self._candidates_state.add_network(
            key=network[0],
            network=network[1],
            candidate=candidate
        )

    def get_existing_networks(
        self
    ) -> dict[str, NetworkCandidate]:
        return self._candidates_state.networks

    def get_existing_network(
        self,
        name: str
    ) -> NetworkCandidate | None:
        return self._candidates_state.get_network(name)

    # ============================
    # IMAGES
    # ============================

    def create_existing_images(self) -> None:
        for service in self._compose_data.services.items():
            self.create_existing_image(service)

    def create_existing_image(
        self,
        service: tuple[str, ServiceYAML]
    ) -> None:

        candidate = self._docker_units.get_image(
            UnitsHelper.image_name(*service)
        )

        if candidate is None:
            return

        self._candidates_state.add_image(
            key=service[0],
            service=service[1],
            candidate=candidate
        )

    def get_existing_images(
        self
    ) -> dict[str, ImageCandidate]:
        return self._candidates_state.images

    def get_existing_image(
        self,
        name: str
    ) -> ImageCandidate | None:
        return self._candidates_state.get_image(name)
