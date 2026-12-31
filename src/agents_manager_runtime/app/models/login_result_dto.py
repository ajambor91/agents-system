from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..enums import AgentStatus


@dataclass(frozen=True)
class LoginResultDTO:
    status: AgentStatus
    break_status: AgentStatus | None = None
    name: str | None = None
    provider: str | None = None
    verification_url: str | None = None
    user_code: str | None = None
    expires_at: float | None = None
    # What the agent runtime says about its logins; only for LOGIN_CHECKED.
    model: str | None = None
    ready: bool | None = None
    profiles: list[dict[str, Any]] | None = None
    exceptions: dict[str, Exception] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "break_status": self.break_status.value if self.break_status else None,
            "name": self.name,
            "provider": self.provider,
            "verification_url": self.verification_url,
            "user_code": self.user_code,
            "expires_at": datetime.fromtimestamp(self.expires_at).astimezone().isoformat(timespec="seconds")
            if self.expires_at else None,
            "model": self.model,
            "ready": self.ready,
            "profiles": self.profiles,
            "exceptions": {key: str(exc) for key, exc in self.exceptions.items()} if self.exceptions else None,
        }
