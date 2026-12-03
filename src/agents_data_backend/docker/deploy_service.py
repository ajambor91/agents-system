from __future__ import annotations

import logging
import time
from typing import Any

from docker.models.containers import Container

from .constants import (
    DEFAULT_HEALTH_TIMEOUT_SECONDS,
    DEFAULT_STOP_TIMEOUT_SECONDS,
    HEALTH_POLL_SECONDS,
)
from .enums import LabelStatus, UnitKind
from .interfaces.compose_state_service import ComposeStateService
from .interfaces.deploy_api import DeployApi
from .interfaces.docker_units_api import DockerUnitsApi
from .models import StatePlan, UnitCheck
from .strategies import UnitDeployStrategy


LOGGER = logging.getLogger(__name__)

OWNED = (LabelStatus.MANAGED, LabelStatus.DRIFTED)


class DeployService(DeployApi):
    """Apply a StatePlan to Docker; resources marked FOREIGN are never touched."""

    _docker_units: DockerUnitsApi
    _compose: ComposeStateService
    _strategies: dict[UnitKind, UnitDeployStrategy]

    def __init__(
        self,
        docker_units: DockerUnitsApi,
        compose: ComposeStateService,
        strategies: list[UnitDeployStrategy],
    ) -> None:
        self._docker_units = docker_units
        self._compose = compose
        self._strategies = {strategy.kind: strategy for strategy in strategies}
        missing = set(UnitKind) - set(self._strategies)
        if missing:
            raise ValueError(f"Missing deploy strategies: {sorted(kind.value for kind in missing)}")

    # ============================
    # ORDER
    # ============================

    def service_order(self) -> list[str]:
        """Topological order of compose services by depends_on; dependencies first."""
        services = self._compose.compose_state.compose_data.services
        order: list[str] = []
        visiting: set[str] = set()

        def visit(key: str) -> None:
            if key in order:
                return
            if key in visiting:
                raise ValueError(f"Dependency cycle at service '{key}'")
            if key not in services:
                raise ValueError(f"Unknown service in depends_on: '{key}'")
            visiting.add(key)
            for dependency_key in services[key].depends_on:
                visit(dependency_key)
            visiting.discard(key)
            order.append(key)

        for key in services:
            visit(key)
        return order

    def _ordered(self, units: list[UnitCheck]) -> list[UnitCheck]:
        position = {key: index for index, key in enumerate(self.service_order())}
        return sorted(units, key=lambda unit: position.get(unit.key, len(position)))

    # ============================
    # CREATE
    # ============================

    def create_missing(self, plan: StatePlan) -> dict[UnitKind, list[str]]:
        """Create missing units in order: volumes, networks, images, containers."""
        created: dict[UnitKind, list[str]] = {kind: [] for kind in UnitKind}
        for kind in UnitKind:
            units = plan.to_create[kind]
            if kind is UnitKind.CONTAINER:
                units = self._ordered(units)
            for unit in units:
                name = self._strategies[kind].create(unit)
                if name is not None:
                    created[kind].append(name)
        return created

    def recreate(self, unit: UnitCheck) -> str | None:
        """Rebuild an image or replace a container we own; volumes and networks are kept."""
        if unit.status not in OWNED:
            raise PermissionError(f"Refusing to recreate {unit.kind.value} '{unit.name}': not managed by this stack")
        if unit.kind is UnitKind.CONTAINER:
            container = self._docker_units.get_container(unit.name)
            if container is not None:
                self._stop(container, DEFAULT_STOP_TIMEOUT_SECONDS)
                self._docker_units.remove_container(container)
            return self._strategies[UnitKind.CONTAINER].create(unit)
        if unit.kind is UnitKind.IMAGE:
            return self._strategies[UnitKind.IMAGE].create(unit)
        raise ValueError(f"{unit.kind.value} units are never recreated")

    # ============================
    # LIFECYCLE
    # ============================

    def start_containers(self, plan: StatePlan, health_timeout: int | None = None) -> dict[str, Any]:
        """Start our stopped containers in dependency order, honoring service_healthy.

        A failed unit does not stop the others; its dependents are skipped and reported.
        """
        timeout = health_timeout or DEFAULT_HEALTH_TIMEOUT_SECONDS
        services = self._compose.compose_state.compose_data.services
        started: list[str] = []
        failed: dict[str, str] = {}
        failed_keys: set[str] = set()

        for unit in self._ordered(plan.checked(UnitKind.CONTAINER, *OWNED)):
            try:
                for dependency_key, dependency in services[unit.key].depends_on.items():
                    if dependency_key in failed_keys:
                        raise RuntimeError(f"dependency '{dependency_key}' failed")
                    if dependency.condition == "service_healthy":
                        self._wait_healthy(plan, dependency_key, timeout)
                container = self._docker_units.get_container(unit.name)
                if container is not None and container.status != "running":
                    self._docker_units.start_container(container)
                    started.append(unit.name)
            except Exception as exc:
                LOGGER.warning("Cannot start container: name=%s reason=%s", unit.name, exc)
                failed[unit.name] = str(exc)
                failed_keys.add(unit.key)
        return {"started": started, "failed": failed}

    def stop_containers(self, plan: StatePlan, timeout: int | None = None) -> list[str]:
        stopped: list[str] = []
        for unit in reversed(self._ordered(plan.checked(UnitKind.CONTAINER, *OWNED))):
            container = self._docker_units.get_container(unit.name)
            if container is not None and container.status in ("running", "restarting"):
                self._stop(container, timeout if timeout is not None else DEFAULT_STOP_TIMEOUT_SECONDS)
                stopped.append(unit.name)
        return stopped

    def remove_containers(self, plan: StatePlan) -> list[str]:
        removed: list[str] = []
        for unit in reversed(self._ordered(plan.checked(UnitKind.CONTAINER, *OWNED))):
            container = self._docker_units.get_container(unit.name)
            if container is None:
                continue
            if container.status in ("running", "restarting"):
                raise RuntimeError(f"Container '{unit.name}' is running; stop it first")
            self._docker_units.remove_container(container)
            removed.append(unit.name)
        return removed

    def remove_networks(self, plan: StatePlan) -> list[str]:
        removed: list[str] = []
        for unit in plan.checked(UnitKind.NETWORK, *OWNED):
            network = self._docker_units.get_network(unit.name)
            if network is not None:
                self._docker_units.remove_network(network)
                removed.append(unit.name)
        return removed

    # ============================
    # HELPERS
    # ============================

    def _stop(self, container: Container, timeout: int) -> None:
        self._docker_units.stop_container(container, timeout)

    def _wait_healthy(self, plan: StatePlan, key: str, timeout: int) -> None:
        unit = plan.find(UnitKind.CONTAINER, key)
        if unit is None:
            raise ValueError(f"Unknown dependency service: '{key}'")
        deadline = time.monotonic() + timeout
        while True:
            container = self._docker_units.get_container(unit.name)
            if container is None:
                raise RuntimeError(f"Service '{key}' has no container")
            state = container.attrs.get("State") or {}
            health = (state.get("Health") or {}).get("Status")
            if health == "healthy":
                return
            if container.status not in ("running", "restarting"):
                raise RuntimeError(f"Service '{key}' is not running (status={container.status})")
            if health is None:
                raise RuntimeError(f"Service '{key}' has no healthcheck; cannot wait for service_healthy")
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Service '{key}' did not become healthy within {timeout}s")
            LOGGER.debug("Waiting for healthy service: key=%s", key)
            time.sleep(HEALTH_POLL_SECONDS)
