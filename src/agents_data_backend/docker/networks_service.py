from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from lib.compose_loader.models import Networks

from .enums import UnitKind
from .helpers import UnitsHelper
from .interfaces.docker_units_api import DockerUnitsApi
from .interfaces.labels_api import LabelsApi
from .models import UnitCheck

if TYPE_CHECKING:
    from .interfaces.candidates_api import CandidatesApi


class NetworksService:
    _labels: LabelsApi
    _docker_units: DockerUnitsApi

    def __init__(self, labels: LabelsApi, docker_units: DockerUnitsApi) -> None:
        self._labels = labels
        self._docker_units = docker_units

    def check_networks_state(
        self, networks_state: Networks, candidates: CandidatesApi
    ) -> dict[str, list[UnitCheck]]:
        to_create: list[UnitCheck] = []
        to_check: list[UnitCheck] = []

        for key, network in networks_state.items():
            expected = self._labels.label_for(UnitKind.NETWORK, key, network.to_mapping())
            unit = UnitCheck(
                kind=UnitKind.NETWORK,
                key=key,
                name=UnitsHelper.network_name(key, network),
                definition=network,
                expected_label=expected,
            )
            existing_network = candidates.get_existing_network(key)
            if existing_network is None:
                to_create.append(unit)
                continue
            docker_network = existing_network.get_docker_network()
            status = self._labels.classify(self._docker_units.labels_of(docker_network), expected)
            to_check.append(replace(unit, status=status, docker_object=docker_network))

        return {"to_create": to_create, "to_check": to_check}
