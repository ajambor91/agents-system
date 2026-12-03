from __future__ import annotations

from typing import Any

from .enums import LabelStatus, UnitKind
from .interfaces.docker_units_api import DockerUnitsApi
from .interfaces.monitor_api import MonitorApi
from .models import StackStatus, StatePlan, UnitCheck, UnitStatus


class MonitorService(MonitorApi):
    """Read the runtime state of the stack containers from Docker; changes nothing."""

    _docker_units: DockerUnitsApi

    def __init__(self, docker_units: DockerUnitsApi) -> None:
        self._docker_units = docker_units

    def check(self, plan: StatePlan) -> StackStatus:
        units: list[UnitStatus] = []
        problems: list[str] = []

        for unit in plan.to_create[UnitKind.CONTAINER]:
            problems.append(f"{unit.key}: container does not exist")

        for unit in plan.checked(UnitKind.CONTAINER):
            if unit.status is LabelStatus.FOREIGN:
                problems.append(f"{unit.key}: container '{unit.name}' is not managed by this stack")
                continue
            status = self._unit_status(unit)
            units.append(status)
            problems.extend(f"{unit.key}: {problem}" for problem in status.problems)

        return StackStatus(
            overall=self._overall(units, problems),
            units=tuple(units),
            problems=tuple(problems),
        )

    def _unit_status(self, unit: UnitCheck) -> UnitStatus:
        container = self._docker_units.get_container(unit.name)
        if container is None:
            return UnitStatus(key=unit.key, name=unit.name, state="missing", problems=("container disappeared",))

        state: dict[str, Any] = container.attrs.get("State") or {}
        status = state.get("Status") or container.status
        health = (state.get("Health") or {}).get("Status")
        problems: list[str] = []
        if unit.status is LabelStatus.DRIFTED:
            problems.append("definition changed; recreate to apply")
        if state.get("Restarting") or status == "restarting":
            problems.append("restarting")
        elif status != "running":
            problems.append(f"not running (status={status}, exit_code={state.get('ExitCode')})")
        if health not in (None, "healthy"):
            problems.append(f"health={health}")

        return UnitStatus(
            key=unit.key,
            name=unit.name,
            state=status,
            health=health,
            exit_code=state.get("ExitCode"),
            restart_count=int(container.attrs.get("RestartCount") or 0),
            started_at=state.get("StartedAt"),
            problems=tuple(problems),
        )

    @staticmethod
    def _overall(units: list[UnitStatus], problems: list[str]) -> str:
        if not any(unit.state == "running" for unit in units):
            return StackStatus.DOWN
        if problems:
            return StackStatus.DEGRADED
        return StackStatus.HEALTHY
