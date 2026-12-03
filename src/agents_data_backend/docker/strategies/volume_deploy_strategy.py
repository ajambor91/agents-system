from __future__ import annotations

from typing import ClassVar

from lib.compose_loader import VolumeDefinition as VolumeDefinitionYAML

from ..enums import UnitKind
from ..models import UnitCheck
from .unit_deploy_strategy import UnitDeployStrategy


class VolumeDeployStrategy(UnitDeployStrategy):
    """Volumes hold data: they are created when missing and never recreated or removed."""

    kind: ClassVar[UnitKind] = UnitKind.VOLUME

    def create(self, unit: UnitCheck) -> str | None:
        volume: VolumeDefinitionYAML = unit.definition
        if volume.external is not False:
            return None
        kwargs = volume.to_docker_kwargs(unit.key)
        kwargs["labels"] = {**kwargs.get("labels", {}), **unit.expected_label.to_docker_labels()}
        self._docker_units.create_volume(**kwargs)
        return kwargs["name"]
