from __future__ import annotations

from typing import ClassVar

from lib.compose_loader import Network as NetworkYAML

from ..enums import UnitKind
from ..models import UnitCheck
from .unit_deploy_strategy import UnitDeployStrategy


class NetworkDeployStrategy(UnitDeployStrategy):

    kind: ClassVar[UnitKind] = UnitKind.NETWORK

    def create(self, unit: UnitCheck) -> str | None:
        network: NetworkYAML = unit.definition
        if network.external is not False:
            return None
        self._docker_units.create_network(
            name=unit.name,
            driver=network.driver or "bridge",
            internal=network.internal,
            attachable=network.attachable,
            labels=unit.expected_label.to_docker_labels(),
        )
        return unit.name
