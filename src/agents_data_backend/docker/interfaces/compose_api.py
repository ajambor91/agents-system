from abc import ABC, abstractmethod

from ..models import StatePlan


class ComposeApi(ABC):

    @abstractmethod
    def check_current_state(self) -> StatePlan:
        pass

    @abstractmethod
    def refresh(self) -> None:
        pass
