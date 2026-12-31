"""Decides whether a request may reach the application."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..models import Caller, Request


class AbstractRuntimeGate(ABC):
    @abstractmethod
    def admit(self, request: Request) -> Caller:
        """The caller, or RuntimeDispatchError when the request is refused."""
