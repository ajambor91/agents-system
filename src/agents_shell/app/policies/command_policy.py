from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import PolicyDecision, ShellRequest


class CommandPolicy(ABC):
    """Decides whether a caller may run a command, before anything is started.

    This is the extension point for command checks (allow/deny lists, per-user
    rules, parsing the command). A policy must not run the command itself and
    must not raise for a normal refusal: return PolicyDecision.deny(...).
    An exception counts as a refusal (fail closed).
    """

    @abstractmethod
    def check(self, request: ShellRequest) -> PolicyDecision:
        pass
