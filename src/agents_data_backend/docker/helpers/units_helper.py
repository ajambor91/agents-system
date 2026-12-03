from __future__ import annotations

from lib.compose_loader import (
    Network as NetworkYAML,
    Service as ServiceYAML,
    VolumeDefinition as VolumeDefinitionYAML,
)

from ..constants import APP_NAME


class UnitsHelper:
    """Docker names of compose units; lookups need names, ownership is decided by labels."""

    def __new__(cls):
        raise Exception("Static only class, cannot create")

    @staticmethod
    def container_name(key: str, service: ServiceYAML) -> str:
        return service.container_name or key

    @staticmethod
    def image_name(key: str, service: ServiceYAML) -> str:
        """The compose image, or a local tag for a service built from a Dockerfile."""
        if service.image:
            return service.image
        return f"{APP_NAME.replace('_', '-')}-{key}:latest"

    @staticmethod
    def volume_name(key: str, volume: VolumeDefinitionYAML) -> str:
        return volume.name or key

    @staticmethod
    def network_name(key: str, network: NetworkYAML) -> str:
        return network.name or key
