from abc import ABC, abstractmethod
from typing import Any

from ..enums import UnitKind
from ..models import StatePlan, UnitCheck


class DeployApi(ABC):

    @abstractmethod
    def service_order(self) -> list[str]:
        pass

    @abstractmethod
    def create_missing(self, plan: StatePlan) -> dict[UnitKind, list[str]]:
        pass

    @abstractmethod
    def recreate(self, unit: UnitCheck) -> str | None:
        pass

    @abstractmethod
    def start_containers(self, plan: StatePlan, health_timeout: int | None = None) -> dict[str, Any]:
        pass

    @abstractmethod
    def stop_containers(self, plan: StatePlan, timeout: int | None = None) -> list[str]:
        pass

    @abstractmethod
    def restart_containers(
        self,
        plan: StatePlan,
        services: list[str] | None = None,
        timeout: int | None = None,
        health_timeout: int | None = None,
    ) -> dict[str, Any]:
        pass

    @abstractmethod
    def retired_containers(self) -> list[str]:
        pass

    @abstractmethod
    def stop_retired(self, timeout: int | None = None) -> list[str]:
        pass

    @abstractmethod
    def remove_retired(self, timeout: int | None = None) -> list[str]:
        pass

    @abstractmethod
    def remove_containers(self, plan: StatePlan) -> list[str]:
        pass

    @abstractmethod
    def remove_networks(self, plan: StatePlan) -> list[str]:
        pass
