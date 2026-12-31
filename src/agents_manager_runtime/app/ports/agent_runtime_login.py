from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, ClassVar


class PendingLogin(ABC):
    """A started login that waits for the user to enter a one-time code in a browser."""

    WAITING: ClassVar[str] = "waiting"
    COMPLETED: ClassVar[str] = "completed"
    FAILED: ClassVar[str] = "failed"
    CANCELLED: ClassVar[str] = "cancelled"

    @property
    @abstractmethod
    def state(self) -> str:
        """WAITING, COMPLETED, FAILED or CANCELLED."""

    @property
    @abstractmethod
    def verification_url(self) -> str | None:
        """Where the user enters the code."""

    @property
    @abstractmethod
    def user_code(self) -> str | None:
        """The one-time code; None until the provider sends it."""

    @property
    @abstractmethod
    def expires_at(self) -> float | None:
        """Unix time until which the code is valid."""

    @property
    @abstractmethod
    def reason(self) -> str | None:
        """Why a FAILED login failed."""

    @abstractmethod
    def wait_for_code(self, timeout: float) -> bool:
        """Whether the code arrived within timeout and the login still waits for it."""

    @abstractmethod
    def cancel(self) -> None:
        """Stop waiting; a finished login needs nothing."""


class AgentRuntimeLogin(ABC):
    """Logins of an agent to model providers, kept by the agent runtime."""

    @abstractmethod
    def start_login(self, agent_name: str, provider: str, profile_id: str) -> PendingLogin:
        """Start a new device-code login saved as profile_id of this agent."""

    @abstractmethod
    def auth_status(self, agent_name: str) -> dict[str, Any]:
        """{"model", "ready", "profiles"}; never credentials."""
