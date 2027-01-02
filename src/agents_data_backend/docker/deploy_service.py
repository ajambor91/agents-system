from __future__ import annotations

import logging
import time
from typing import Any

from docker.models.containers import Container

from .constants import (
    ACTIVE_STATES,
    APP_NAME,
    DEFAULT_HEALTH_TIMEOUT_SECONDS,
    DEFAULT_STOP_TIMEOUT_SECONDS,
    HEALTH_POLL_SECONDS,
    LABEL_PREFIX,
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
                self._docker_units.stop_container(container, DEFAULT_STOP_TIMEOUT_SECONDS)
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
        return self._start(plan, self._owned_containers(plan), health_timeout)

    def _start(self, plan: StatePlan, units: list[UnitCheck], health_timeout: int | None) -> dict[str, Any]:
        timeout = health_timeout if health_timeout is not None else DEFAULT_HEALTH_TIMEOUT_SECONDS
        services = self._compose.compose_state.compose_data.services
        started: list[str] = []
        failed: dict[str, str] = {}
        failed_keys: set[str] = set()

        for unit in units:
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
        return [unit.name for unit in reversed(self._owned_containers(plan)) if self._stop_if_active(unit, timeout)]

    def restart_containers(
        self,
        plan: StatePlan,
        services: list[str] | None = None,
        timeout: int | None = None,
        health_timeout: int | None = None,
    ) -> dict[str, Any]:
        """Stop dependents first, then start dependencies first.

        A container that cannot be stopped does not keep the others down: every
        stopped container is started again and each failure is reported.
        Containers that were already stopped are started as well.
        """
        units = self._selected_containers(plan, services)
        stopped: list[str] = []
        failed: dict[str, str] = {}
        for unit in reversed(units):
            try:
                if self._stop_if_active(unit, timeout):
                    stopped.append(unit.name)
            except Exception as exc:
                LOGGER.warning("Cannot stop container: name=%s reason=%s", unit.name, exc)
                failed[unit.name] = str(exc)
        start = self._start(plan, units, health_timeout)
        failed.update(start["failed"])
        return {
            "restarted": [name for name in start["started"] if name in stopped],
            "started": [name for name in start["started"] if name not in stopped],
            "failed": failed,
        }

    def _selected_containers(self, plan: StatePlan, services: list[str] | None) -> list[UnitCheck]:
        """Our containers of the given compose services; an unusable name fails before anything stops."""
        owned = self._owned_containers(plan)
        if services is None:
            return owned
        for key in services:
            unit = plan.find(UnitKind.CONTAINER, key)
            if unit is None:
                raise LookupError(f"Unknown compose service: '{key}'; known: {', '.join(self.service_order())}")
            if not unit.exists:
                raise LookupError(f"Service '{key}' has no container; create it with docker_up")
            if unit.status not in OWNED:
                raise PermissionError(f"Refusing to restart container '{unit.name}': not managed by this stack")
        selected = [unit for unit in owned if unit.key in services]
        for unit in selected:
            self._check_other_dependencies(plan, unit, services)
        return selected

    def _check_other_dependencies(self, plan: StatePlan, unit: UnitCheck, services: list[str]) -> None:
        """A service whose dependency is down could be stopped, but not started again."""
        for key, dependency in self._compose.compose_state.compose_data.services[unit.key].depends_on.items():
            if key in services or dependency.condition != "service_healthy":
                continue
            needed = plan.find(UnitKind.CONTAINER, key)
            container = self._docker_units.get_container(needed.name) if needed is not None else None
            if container is None or container.status != "running":
                raise RuntimeError(
                    f"Service '{unit.key}' needs '{key}', which is not running; restart both: --service {key},{unit.key}")

    def retired_containers(self) -> list[str]:
        """Ours, left by services that the compose file no longer names, for example after a new name."""
        return [container.name for container in self._retired()]

    def stop_retired(self, timeout: int | None = None) -> list[str]:
        return [container.name for container in self._retired() if self._stop(container, timeout)]

    def remove_retired(self, timeout: int | None = None) -> list[str]:
        """They may hold a port that a service of today needs. What they kept in volumes stays."""
        retired = self._retired()
        for container in retired:
            self._stop(container, timeout)
            self._docker_units.remove_container(container)
        return [container.name for container in retired]

    def remove_containers(self, plan: StatePlan) -> list[str]:
        removed: list[str] = []
        for unit in reversed(self._owned_containers(plan)):
            container = self._docker_units.get_container(unit.name)
            if container is None:
                continue
            if container.status in ACTIVE_STATES:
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

    def _owned_containers(self, plan: StatePlan) -> list[UnitCheck]:
        """Our containers, dependencies first."""
        return self._ordered(plan.checked(UnitKind.CONTAINER, *OWNED))

    def _retired(self) -> list[Container]:
        services = self._compose.compose_state.compose_data.services
        ours = self._docker_units.containers_labelled({f"{LABEL_PREFIX}.app_name": APP_NAME, f"{LABEL_PREFIX}.kind": UnitKind.CONTAINER.value})
        retired = [container for container in ours if self._docker_units.labels_of(container).get(f"{LABEL_PREFIX}.service_name") not in services]
        return sorted(retired, key=lambda container: container.name)

    def _stop_if_active(self, unit: UnitCheck, timeout: int | None) -> bool:
        return self._stop(self._docker_units.get_container(unit.name), timeout)

    def _stop(self, container: Container | None, timeout: int | None) -> bool:
        if container is None or container.status not in ACTIVE_STATES:
            return False
        self._docker_units.stop_container(container, timeout if timeout is not None else DEFAULT_STOP_TIMEOUT_SECONDS)
        return True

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
