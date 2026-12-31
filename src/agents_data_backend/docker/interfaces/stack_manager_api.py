from abc import ABC, abstractmethod
from typing import Any

import docker


class StackManagerApi(ABC):

    @property
    @abstractmethod
    def docker_client(self) -> docker.DockerClient:
        pass

    @property
    @abstractmethod
    def docker_compose_file(self) -> str:
        pass

    @abstractmethod
    def refresh(self) -> None:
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
