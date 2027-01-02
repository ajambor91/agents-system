from abc import ABC, abstractmethod
from typing import Any, Mapping

from docker.models.containers import Container
from docker.models.volumes import Volume
from docker.models.networks import Network
from docker.models.images import Image


class DockerUnitsApi(ABC):

    # ============================
    # READ
    # ============================

    @abstractmethod
    def get_container(self, name: str) -> Container | None:
        pass

    @abstractmethod
    def containers_labelled(self, labels: Mapping[str, str]) -> list[Container]:
        pass

    @abstractmethod
    def get_volume(self, name: str) -> Volume | None:
        pass

    @abstractmethod
    def get_network(self, name: str) -> Network | None:
        pass

    @abstractmethod
    def get_image(self, name: str) -> Image | None:
        pass

    @abstractmethod
    def labels_of(self, unit: Container | Volume | Network | Image) -> Mapping[str, Any]:
        pass

    # ============================
    # WRITE
    # ============================

    @abstractmethod
    def create_volume(self, **kwargs: Any) -> Volume:
        pass

    @abstractmethod
    def create_network(self, **kwargs: Any) -> Network:
        pass

    @abstractmethod
    def remove_network(self, network: Network) -> None:
        pass

    @abstractmethod
    def build_image(self, **kwargs: Any) -> Image:
        pass

    @abstractmethod
    def pull_image(self, name: str) -> Image:
        pass

    @abstractmethod
    def create_container(self, **kwargs: Any) -> Container:
        pass

    @abstractmethod
    def connect_network(self, network_name: str, container: Container, **kwargs: Any) -> None:
        pass

    @abstractmethod
    def disconnect_network(self, network_name: str, container: Container) -> None:
        pass

    @abstractmethod
    def start_container(self, container: Container) -> None:
        pass

    @abstractmethod
    def stop_container(self, container: Container, timeout: int) -> None:
        pass

    @abstractmethod
    def remove_container(self, container: Container) -> None:
        pass
