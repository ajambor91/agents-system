from __future__ import annotations

import logging
from typing import Any, Mapping

import docker
from docker.errors import NotFound
from docker.models.containers import Container
from docker.models.volumes import Volume
from docker.models.networks import Network
from docker.models.images import Image

from .interfaces import DockerUnitsInternal


LOGGER = logging.getLogger(__name__)


class DockerUnitsService(DockerUnitsInternal):
    """The only service talking to docker.DockerClient."""

    _docker_client: docker.DockerClient | None = None

    def initialize(self, **kwargs) -> None:
        docker_client = kwargs.get("docker_client")
        if not isinstance(docker_client, docker.DockerClient):
            raise TypeError("Invalid docker.DockerClient")
        self._docker_client = docker_client

    @property
    def _client(self) -> docker.DockerClient:
        if self._docker_client is None:
            raise RuntimeError("DockerUnitsService not initialized")
        return self._docker_client

    # ============================
    # READ
    # ============================

    def get_container(self, name: str) -> Container | None:
        try:
            return self._client.containers.get(name)
        except NotFound:
            return None

    def containers_labelled(self, labels: Mapping[str, str]) -> list[Container]:
        """Also the stopped ones."""
        return self._client.containers.list(all=True, filters={"label": [f"{name}={value}" for name, value in labels.items()]})

    def get_volume(self, name: str) -> Volume | None:
        try:
            return self._client.volumes.get(name)
        except NotFound:
            return None

    def get_network(self, name: str) -> Network | None:
        try:
            return self._client.networks.get(name)
        except NotFound:
            return None

    def get_image(self, name: str) -> Image | None:
        try:
            return self._client.images.get(name)
        except NotFound:
            return None

    def labels_of(self, unit: Container | Volume | Network | Image) -> Mapping[str, Any]:
        if isinstance(unit, (Container, Image)):
            return unit.labels or {}
        return (unit.attrs or {}).get("Labels") or {}

    # ============================
    # WRITE
    # ============================

    def create_volume(self, **kwargs: Any) -> Volume:
        LOGGER.info("Creating docker volume: name=%s", kwargs.get("name"))
        return self._client.volumes.create(**kwargs)

    def create_network(self, **kwargs: Any) -> Network:
        LOGGER.info("Creating docker network: name=%s", kwargs.get("name"))
        return self._client.networks.create(**kwargs)

    def remove_network(self, network: Network) -> None:
        LOGGER.info("Removing docker network: name=%s", network.name)
        network.remove()

    def build_image(self, **kwargs: Any) -> Image:
        LOGGER.info("Building docker image: tag=%s", kwargs.get("tag"))
        image, _logs = self._client.images.build(**kwargs)
        return image

    def pull_image(self, name: str) -> Image:
        repository, _, tag = name.rpartition(":") if ":" in name.split("/")[-1] else (name, "", "latest")
        LOGGER.info("Pulling docker image: repository=%s tag=%s", repository, tag)
        return self._client.images.pull(repository, tag=tag)

    def create_container(self, **kwargs: Any) -> Container:
        LOGGER.info("Creating docker container: name=%s", kwargs.get("name"))
        return self._client.containers.create(**kwargs)

    def connect_network(self, network_name: str, container: Container, **kwargs: Any) -> None:
        self._client.networks.get(network_name).connect(container, **kwargs)

    def disconnect_network(self, network_name: str, container: Container) -> None:
        self._client.networks.get(network_name).disconnect(container)

    def start_container(self, container: Container) -> None:
        LOGGER.info("Starting docker container: name=%s", container.name)
        container.start()

    def stop_container(self, container: Container, timeout: int) -> None:
        LOGGER.info("Stopping docker container: name=%s", container.name)
        container.stop(timeout=timeout)

    def remove_container(self, container: Container) -> None:
        LOGGER.info("Removing docker container: name=%s", container.name)
        container.remove()
