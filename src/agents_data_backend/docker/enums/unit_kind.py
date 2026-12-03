from enum import Enum


class UnitKind(str, Enum):
    """Kinds of Docker resources managed from the compose file, in creation order."""
    VOLUME = "volume"
    NETWORK = "network"
    IMAGE = "image"
    CONTAINER = "container"
