"""Contract between the runtime server and what executes requests."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..models import Request


class AbstractRuntimeDispatcher(ABC):
    @abstractmethod
    def dispatch(self, request: Request) -> Any:
        """Execute the request and return a JSON-serializable result.

        Raise RuntimeDispatchError for a failure the client should see.
        """

    @abstractmethod
    def shutdown(self, *, wait: bool = True) -> None:
        """Stop the execution threads."""
