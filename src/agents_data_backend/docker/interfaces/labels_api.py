from abc import ABC, abstractmethod
from typing import Any, Mapping

from ..enums import LabelStatus, UnitKind
from ..models import Label


class LabelsApi(ABC):

    @abstractmethod
    def label_for(self, kind: UnitKind, key: str, definition: Mapping[str, Any]) -> Label:
        pass

    @abstractmethod
    def classify(self, docker_labels: Mapping[str, Any] | None, expected: Label) -> LabelStatus:
        pass
