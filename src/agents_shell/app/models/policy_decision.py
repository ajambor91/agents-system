from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    """Answer of a CommandPolicy: run the command or refuse it, with a reason."""

    allowed: bool
    rule: str
    reason: str | None = None

    @classmethod
    def allow(cls, rule: str) -> PolicyDecision:
        return cls(allowed=True, rule=rule)

    @classmethod
    def deny(cls, rule: str, reason: str) -> PolicyDecision:
        return cls(allowed=False, rule=rule, reason=reason)

    def to_dict(self) -> dict[str, object]:
        return {"allowed": self.allowed, "rule": self.rule, "reason": self.reason}
