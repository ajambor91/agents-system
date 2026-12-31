from abc import ABC, abstractmethod
from typing import Any


class DockerManager(ABC):
    """Public API of the Docker stack, as seen by the application layer."""

    @abstractmethod
    def refresh(self) -> dict[str, Any]:
        pass

    @abstractmethod
    def status(self) -> dict[str, Any]:
        pass

    @abstractmethod
    def run(self, recreate: bool = False, health_timeout: int | None = None) -> dict[str, Any]:
        pass

    @abstractmethod
    def stop(self, timeout: int | None = None) -> dict[str, Any]:
        pass

    @abstractmethod
    def restart(self, services: list[str] | None = None, timeout: int | None = None,
                health_timeout: int | None = None) -> dict[str, Any]:
        pass

    @abstractmethod
    def remove(self, timeout: int | None = None) -> dict[str, Any]:
        pass
