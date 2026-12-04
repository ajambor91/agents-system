from __future__ import annotations

from ..models import PolicyDecision, ShellRequest
from .command_policy import CommandPolicy


class AllowAllPolicy(CommandPolicy):
    """Default policy: every command is allowed.

    The command still runs only with the caller's own uid, gid and groups,
    so allowing it never grants more than the caller already has.
    """

    RULE = "allow-all"

    def check(self, request: ShellRequest) -> PolicyDecision:
        return PolicyDecision.allow(self.RULE)
