from abc import ABC, abstractmethod

from ..compose_state import ComposeState


class ComposeStateService(ABC):
    @property
    @abstractmethod
    def compose_state(self) -> ComposeState:
        pass
