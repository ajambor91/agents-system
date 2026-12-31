"""The caller of the request a worker thread is running."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from .models import Caller

_CALLER: ContextVar[Caller | None] = ContextVar("agents_system_runtime_caller", default=None)


def current_caller() -> Caller | None:
    """None outside a runtime, and in a runtime without a gate."""
    return _CALLER.get()


@contextmanager
def calling(caller: Caller | None) -> Iterator[None]:
    token = _CALLER.set(caller)
    try:
        yield
    finally:
        _CALLER.reset(token)
