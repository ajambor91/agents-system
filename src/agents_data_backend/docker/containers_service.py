from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from lib.compose_loader import Service as ServiceYAML
from lib.compose_loader.models import Services

from .enums import LabelStatus, UnitKind
from .helpers import BuildSourceHelper, UnitsHelper
from .interfaces.docker_units_api import DockerUnitsApi
from .interfaces.labels_api import LabelsApi
from .models import UnitCheck

if TYPE_CHECKING:
    from .interfaces.candidates_api import CandidatesApi


class ContainersService:
    """Check containers and the images they run."""

    _labels: LabelsApi
    _docker_units: DockerUnitsApi
    _compose_dir: Path

    def __init__(self, labels: LabelsApi, docker_units: DockerUnitsApi, compose_dir: Path) -> None:
        self._labels = labels
        self._docker_units = docker_units
        self._compose_dir = compose_dir

    def check_containers_state(
        self, services_state: Services, candidates: CandidatesApi
    ) -> dict[str, list[UnitCheck]]:
        to_create: list[UnitCheck] = []
        to_check: list[UnitCheck] = []

        for key, service in services_state.items():
            expected = self._labels.label_for(UnitKind.CONTAINER, key, {**service.to_mapping(), **self._source(service)})
            unit = UnitCheck(
                kind=UnitKind.CONTAINER,
                key=key,
                name=UnitsHelper.container_name(key, service),
                definition=service,
                expected_label=expected,
            )
            existing_container = candidates.get_existing_container(key)
            if existing_container is None:
                to_create.append(unit)
                continue
            docker_container = existing_container.get_docker_container()
            status = self._labels.classify(self._docker_units.labels_of(docker_container), expected)
            to_check.append(replace(unit, status=status, docker_object=docker_container))

        return {"to_create": to_create, "to_check": to_check}

    def check_images_state(
        self, services_state: Services, candidates: CandidatesApi
    ) -> dict[str, list[UnitCheck]]:
        """Built images carry our label; pulled images are shared and count as managed when present."""
        to_create: list[UnitCheck] = []
        to_check: list[UnitCheck] = []

        for key, service in services_state.items():
            name = UnitsHelper.image_name(key, service)
            expected = self._labels.label_for(UnitKind.IMAGE, key, self.image_definition(name, service))
            unit = UnitCheck(
                kind=UnitKind.IMAGE,
                key=key,
                name=name,
                definition=service,
                expected_label=expected,
            )
            existing_image = candidates.get_existing_image(key)
            if existing_image is None:
                to_create.append(unit)
                continue
            docker_image = existing_image.get_docker_image()
            status = (
                self._labels.classify(self._docker_units.labels_of(docker_image), expected)
                if service.build is not None
                else LabelStatus.MANAGED
            )
            to_check.append(replace(unit, status=status, docker_object=docker_image))

        return {"to_create": to_create, "to_check": to_check}

    def image_definition(self, name: str, service: ServiceYAML) -> dict[str, Any]:
        return {
            "image": name,
            "build": service.build.to_mapping() if service.build is not None else None,
            **self._source(service),
        }

    def _source(self, service: ServiceYAML) -> dict[str, Any]:
        """New code in the build context makes both the image and its container outdated."""
        if service.build is None:
            return {}
        context = (self._compose_dir / (service.build.context or ".")).resolve()
        return {"build_source": BuildSourceHelper.fingerprint(context, service.build.dockerfile)}
