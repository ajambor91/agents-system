from __future__ import annotations

from typing import Any, Mapping

from .constants import APP_NAME
from .enums import LabelStatus, UnitKind
from .helpers import LabelsHelper
from .interfaces.labels_api import LabelsApi
from .models import Label


class LabelsService(LabelsApi):
    """Create expected labels and decide ownership of existing Docker resources."""

    _app_name: str

    def __init__(self, app_name: str = APP_NAME) -> None:
        self._app_name = app_name

    def label_for(self, kind: UnitKind, key: str, definition: Mapping[str, Any]) -> Label:
        return LabelsHelper.create_label_from(
            app_name=self._app_name,
            kind=kind.value,
            service_name=key,
            definition=definition,
        )

    def classify(self, docker_labels: Mapping[str, Any] | None, expected: Label) -> LabelStatus:
        actual = Label.from_docker_labels(docker_labels)
        if actual is None or not LabelsHelper.is_same_owner(actual, expected):
            return LabelStatus.FOREIGN
        if LabelsHelper.compare_labels(actual, expected):
            return LabelStatus.MANAGED
        return LabelStatus.DRIFTED
