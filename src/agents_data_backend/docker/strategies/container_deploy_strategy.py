from __future__ import annotations

import re
from pathlib import Path
from typing import Any, ClassVar

from docker.types import Healthcheck as DockerHealthcheck, Mount

from lib.compose_loader import Service as ServiceYAML

from ..enums import UnitKind
from ..helpers import UnitsHelper
from ..models import UnitCheck
from .unit_deploy_strategy import UnitDeployStrategy


class ContainerDeployStrategy(UnitDeployStrategy):
    """Create a container (not started) from a compose service definition."""

    kind: ClassVar[UnitKind] = UnitKind.CONTAINER

    _RESTART_POLICIES: ClassVar[frozenset[str]] = frozenset({"always", "unless-stopped", "on-failure"})
    _DURATION_UNITS: ClassVar[dict[str, int]] = {
        "us": 1_000,
        "ms": 1_000_000,
        "s": 1_000_000_000,
        "m": 60_000_000_000,
        "h": 3_600_000_000_000,
    }
    _DURATION_PART: ClassVar[re.Pattern[str]] = re.compile(r"(\d+(?:\.\d+)?)(us|ms|s|m|h)")

    def create(self, unit: UnitCheck) -> str | None:
        service: ServiceYAML = unit.definition
        attachments = list(service.networks.items())

        kwargs: dict[str, Any] = {
            "image": UnitsHelper.image_name(unit.key, service),
            "name": unit.name,
            "detach": True,
            "labels": unit.expected_label.to_docker_labels(),
            "environment": {
                variable: value
                for variable, value in service.environment.to_mapping().items()
                if value is not None
            },
            "ports": self._ports(service),
            "mounts": self._mounts(service),
        }
        if service.command is not None:
            kwargs["command"] = service.command
        if service.entrypoint is not None:
            kwargs["entrypoint"] = service.entrypoint
        restart_policy = self._restart_policy(service.restart)
        if restart_policy is not None:
            kwargs["restart_policy"] = restart_policy
        healthcheck = self._healthcheck(service)
        if healthcheck is not None:
            kwargs["healthcheck"] = healthcheck
        if attachments:
            kwargs["network"] = self._network_name(attachments[0][0])

        container = self._docker_units.create_container(**kwargs)

        # The network given at creation has no aliases; reconnect every attachment
        # so the other services resolve this one by its compose key, as in Compose.
        for index, (network_key, attachment) in enumerate(attachments):
            network_name = self._network_name(network_key)
            if index == 0:
                self._docker_units.disconnect_network(network_name, container)
            self._docker_units.connect_network(
                network_name,
                container,
                aliases=[unit.key, *attachment.aliases],
                ipv4_address=attachment.ipv4_address,
                ipv6_address=attachment.ipv6_address,
            )

        return unit.name

    # ============================
    # MAPPING
    # ============================

    def _network_name(self, key: str) -> str:
        networks = self._compose_data.networks
        return UnitsHelper.network_name(key, networks[key]) if key in networks else key

    def _ports(self, service: ServiceYAML) -> dict[str, Any]:
        ports: dict[str, Any] = {}
        for port in service.ports:
            container_port = f"{port.target}/{port.protocol}"
            if port.published is None:
                ports[container_port] = None
            elif port.host_ip:
                ports[container_port] = (port.host_ip, int(port.published))
            else:
                ports[container_port] = int(port.published)
        return ports

    def _mounts(self, service: ServiceYAML) -> list[Mount]:
        volumes = self._compose_data.volumes
        mounts: list[Mount] = []
        for volume in service.volumes:
            if volume.type == "bind":
                source = Path(volume.source or "")
                if not source.is_absolute():
                    source = (self._compose_dir / source).resolve()
                    # Compose creates a missing bind source directory; keep that behavior.
                    if not source.exists():
                        source.mkdir(parents=True)
                elif not source.exists():
                    # Elsewhere on the host an empty directory would only hide that something was not set up.
                    raise ValueError(f"Missing on this host: {source}, which {service.name} needs")
                mounts.append(Mount(target=volume.target, source=str(source), type="bind", read_only=volume.read_only))
            elif volume.type == "volume":
                source = volume.source
                if source in volumes:
                    source = UnitsHelper.volume_name(source, volumes[source])
                mounts.append(Mount(target=volume.target, source=source, type="volume", read_only=volume.read_only))
            elif volume.type == "tmpfs":
                mounts.append(Mount(target=volume.target, source=None, type="tmpfs"))
            else:
                raise ValueError(f"Unsupported mount type: {volume.type}")
        return mounts

    def _restart_policy(self, restart: str | None) -> dict[str, Any] | None:
        if restart is None or restart == "no":
            return None
        policy, _, retries = restart.partition(":")
        if policy not in self._RESTART_POLICIES:
            raise ValueError(f"Unsupported restart policy: {restart}")
        result: dict[str, Any] = {"Name": policy}
        if retries:
            result["MaximumRetryCount"] = int(retries)
        return result

    def _healthcheck(self, service: ServiceYAML) -> DockerHealthcheck | None:
        healthcheck = service.healthcheck
        if healthcheck is None:
            return None
        if healthcheck.disable:
            return DockerHealthcheck(test=["NONE"])
        test = healthcheck.test
        if isinstance(test, str):
            test = ["CMD-SHELL", test]
        return DockerHealthcheck(
            test=test,
            interval=self.duration_ns(healthcheck.interval),
            timeout=self.duration_ns(healthcheck.timeout),
            retries=healthcheck.retries,
            start_period=self.duration_ns(healthcheck.start_period),
        )

    @classmethod
    def duration_ns(cls, value: str | None) -> int | None:
        """Convert a compose duration such as '1m30s' into nanoseconds."""
        if value is None:
            return None
        parts = cls._DURATION_PART.findall(value)
        if not parts or "".join(number + unit for number, unit in parts) != value:
            raise ValueError(f"Invalid duration: {value}")
        return int(sum(float(number) * cls._DURATION_UNITS[unit] for number, unit in parts))
