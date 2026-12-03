from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import ClassVar

from lib.compose_loader import ComposeData

from ..enums import UnitKind
from ..interfaces.compose_state_service import ComposeStateService
from ..interfaces.docker_units_api import DockerUnitsApi
from ..models import UnitCheck


class UnitDeployStrategy(ABC):
    """Create one kind of Docker resource from its compose definition."""

    kind: ClassVar[UnitKind]

    _docker_units: DockerUnitsApi
    _compose: ComposeStateService

    def __init__(self, docker_units: DockerUnitsApi, compose: ComposeStateService) -> None:
        self._docker_units = docker_units
        self._compose = compose

    @abstractmethod
    def create(self, unit: UnitCheck) -> str | None:
        """Create the resource; return its Docker name, or None when it must not be created."""

    @property
    def _compose_data(self) -> ComposeData:
        return self._compose.compose_state.compose_data

    @property
    def _compose_dir(self) -> Path:
        return self._compose.compose_state.path.parent
