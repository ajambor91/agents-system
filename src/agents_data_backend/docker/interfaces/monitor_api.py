from abc import ABC, abstractmethod

from ..models import StackStatus, StatePlan


class MonitorApi(ABC):

    @abstractmethod
    def check(self, plan: StatePlan) -> StackStatus:
        pass
