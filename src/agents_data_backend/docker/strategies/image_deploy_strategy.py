from __future__ import annotations

from typing import Any, ClassVar

from lib.compose_loader import Service as ServiceYAML

from ..enums import UnitKind
from ..models import UnitCheck
from .unit_deploy_strategy import UnitDeployStrategy


class ImageDeployStrategy(UnitDeployStrategy):
    """Build images of services with build:, pull the others."""

    kind: ClassVar[UnitKind] = UnitKind.IMAGE

    def create(self, unit: UnitCheck) -> str | None:
        service: ServiceYAML = unit.definition
        if service.build is None:
            self._docker_units.pull_image(unit.name)
            return unit.name

        build = service.build
        kwargs: dict[str, Any] = {
            "path": str((self._compose_dir / (build.context or ".")).resolve()),
            "tag": unit.name,
            "rm": True,
            "labels": unit.expected_label.to_docker_labels(),
        }
        if build.dockerfile:
            kwargs["dockerfile"] = build.dockerfile
        if build.target:
            kwargs["target"] = build.target
        if build.args:
            kwargs["buildargs"] = {arg: str(value) for arg, value in build.args.items()}
        self._docker_units.build_image(**kwargs)
        return unit.name
