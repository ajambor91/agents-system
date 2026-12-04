#!/usr/bin/env python3
"""Root runtime for the Docker layer: `python -m agents_data_backend.runtime`.

Docker needs root, while the shared runtime runs as the system user. This
process runs as root (agents-system-docker.service), serves only
DockerRuntimeApi on SYSTEM_DOCKER_RUNTIME_SOCKET and gives the socket to
USER_GROUP with mode 0660, so the shared runtime can call it.
"""
from __future__ import annotations

from _runtime.app import InstanceManager, MainRuntime
from lib.configuration import Configuration
from lib.logging_config import configure_logging
from shared.get_config import get_config

from ..docker import Transport
from . import DOCKER_RUNTIME_MODULE, DockerRuntimeApi


def build_runtime(configuration: Configuration) -> MainRuntime:
    """Register the Docker API under its module name and bind the socket settings."""
    Transport.set_configuration(configuration)
    instance_manager = InstanceManager()
    instance_manager.register(DOCKER_RUNTIME_MODULE, DockerRuntimeApi, DockerRuntimeApi())
    settings = type(configuration)
    return MainRuntime(
        instance_manager,
        configuration,
        socket_path=settings.SYSTEM_DOCKER_RUNTIME_SOCKET,
        socket_group=settings.USER_GROUP,
    )


def main() -> int:
    configure_logging("agents-system-docker-runtime")
    build_runtime(get_config()).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
