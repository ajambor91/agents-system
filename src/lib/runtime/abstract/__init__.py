"""Abstract contracts of the runtime package."""

from .abstract_runtime_gate import AbstractRuntimeGate
from .runtime_dispatcher import AbstractRuntimeDispatcher

__all__ = ["AbstractRuntimeDispatcher", "AbstractRuntimeGate"]
