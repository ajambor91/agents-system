"""The hard barrier of the server's configuration. It only forbids and nothing lifts it.

Kept apart from keys and seals: a fault there must not switch this off.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .consts import ACTIONS, ANY_ACTION
from .exceptions import ConfigurationInvalid
from .resources import is_resource, is_within

EVERYONE = "everyone"
NOT_OWNER = "not_owner"


def actions_of(value: Any, where: str) -> frozenset[str]:
    if (not isinstance(value, list) or not value
            or any(not isinstance(action, str) or action not in (*ACTIONS, ANY_ACTION) for action in value)):
        raise ConfigurationInvalid(f"{where}: wrong actions {value!r}")
    return frozenset(ACTIONS if ANY_ACTION in value else value)


@dataclass(frozen=True, slots=True)
class BarrierRule:
    resource: str
    actions: frozenset[str]
    who: str
    reason: str

    def forbids(self, subject: str, action: str, resource: str) -> bool:
        if action not in self.actions or not is_within(resource, self.resource):
            return False
        if self.who == EVERYONE:
            return True
        below = resource[len(self.resource) + 1:].split("/")
        return below[0] != subject


class HardBarrier:
    def __init__(self, configuration: Mapping[str, Any] | None) -> None:
        """Raises ConfigurationInvalid: the service must not start with a barrier it does not understand."""
        self.rules: tuple[BarrierRule, ...] = ()
        self.enabled = False
        if configuration is None:
            return
        if not isinstance(configuration, Mapping) or set(configuration) - {"enabled", "rules"}:
            raise ConfigurationInvalid("hard_barrier: only enabled and rules")
        if type(configuration.get("enabled")) is not bool:
            raise ConfigurationInvalid("hard_barrier.enabled must be true or false")
        rules = configuration.get("rules", [])
        if not isinstance(rules, list):
            raise ConfigurationInvalid("hard_barrier.rules must be a list")
        # Rules of a disabled barrier are checked too: a typo should show before the day it is needed.
        parsed = tuple(self._rule(rule, number) for number, rule in enumerate(rules, start=1))
        if not configuration["enabled"]:
            return
        if not parsed:
            raise ConfigurationInvalid("hard_barrier is enabled without rules")
        self.enabled, self.rules = True, parsed

    def forbidding_rule(self, subject: str, action: str, resource: str) -> BarrierRule | None:
        return next((rule for rule in self.rules if rule.forbids(subject, action, resource)), None)

    @staticmethod
    def _rule(rule: Any, number: int) -> BarrierRule:
        where = f"hard_barrier rule {number}"
        if not isinstance(rule, Mapping) or set(rule) != {"resource", "actions", "who", "reason"}:
            raise ConfigurationInvalid(f"{where}: needs exactly resource, actions, who, reason")
        if not is_resource(rule["resource"]):
            raise ConfigurationInvalid(f"{where}: wrong resource {rule['resource']!r}")
        if rule["who"] not in (EVERYONE, NOT_OWNER):
            raise ConfigurationInvalid(f"{where}: who must be {EVERYONE} or {NOT_OWNER}")
        if not isinstance(rule["reason"], str) or not rule["reason"].strip():
            raise ConfigurationInvalid(f"{where}: needs a reason")
        return BarrierRule(resource=rule["resource"], actions=actions_of(rule["actions"], where),
                           who=rule["who"], reason=rule["reason"])
