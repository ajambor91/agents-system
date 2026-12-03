from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from lib.compose_loader.models import VolumeDefinitions

from .enums import UnitKind
from .helpers import UnitsHelper
from .interfaces.docker_units_api import DockerUnitsApi
from .interfaces.labels_api import LabelsApi
from .models import UnitCheck

if TYPE_CHECKING:
    from .interfaces.candidates_api import CandidatesApi


class VolumesService:
    _labels: LabelsApi
    _docker_units: DockerUnitsApi

    def __init__(self, labels: LabelsApi, docker_units: DockerUnitsApi) -> None:
        self._labels = labels
        self._docker_units = docker_units

    def check_volumes_state(
        self, volumes_state: VolumeDefinitions, candidates: CandidatesApi
    ) -> dict[str, list[UnitCheck]]:
        to_create: list[UnitCheck] = []
        to_check: list[UnitCheck] = []

        for key, volume in volumes_state.items():
            expected = self._labels.label_for(UnitKind.VOLUME, key, volume.to_mapping())
            unit = UnitCheck(
                kind=UnitKind.VOLUME,
                key=key,
                name=UnitsHelper.volume_name(key, volume),
                definition=volume,
                expected_label=expected,
            )
            existing_volume = candidates.get_existing_volume(key)
            if existing_volume is None:
                to_create.append(unit)
                continue
            docker_volume = existing_volume.get_docker_volume()
            status = self._labels.classify(self._docker_units.labels_of(docker_volume), expected)
            to_check.append(replace(unit, status=status, docker_object=docker_volume))

        return {"to_create": to_create, "to_check": to_check}
