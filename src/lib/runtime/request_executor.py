"""Bounded worker pool shared by the dispatchers."""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import CancelledError, ThreadPoolExecutor
from typing import Any

from .current_caller import calling
from .exceptions import RuntimeDispatchError
from .models import Request

LOGGER = logging.getLogger(__name__)


class _CallerGone(Exception):
    """The caller closed its connection before a worker was free."""


class RequestExecutor:
    """Run the action of each request in one of max_workers threads and wait for its result.

    A request whose caller hung up while it waited for a free worker is dropped:
    nobody would see the result, and the action may change the host. An action
    that has already started always runs to its end.
    """

    def __init__(self, *, max_workers: int, thread_name: str) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be at least 1")
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix=thread_name)

    def execute(self, request: Request, name: str, action: Callable[..., Any], kwargs: dict[str, Any]) -> Any:
        """name: how the action is called in errors and in the log."""
        try:
            future = self._executor.submit(self._start, request, action, kwargs)
        except RuntimeError as exc:  # the pool was shut down
            raise self._stopping(name) from exc
        try:
            return future.result()
        except CancelledError as exc:
            raise self._stopping(name) from exc
        except _CallerGone as exc:
            LOGGER.warning("Dropped request of a disconnected caller: request_id=%s action=%s", request.request_id, name)
            raise RuntimeDispatchError("CALLER_GONE", f"Caller disconnected before the start: {name}") from exc
        except Exception as exc:
            LOGGER.exception("Runtime action failed: %s", name)
            raise RuntimeDispatchError(
                "ACTION_FAILED",
                f"Action failed: {name}",
                details={"exception": type(exc).__name__, "message": str(exc)},
            ) from exc

    def shutdown(self, *, wait: bool = True) -> None:
        """Let started actions finish; the ones still waiting are cancelled."""
        self._executor.shutdown(wait=wait, cancel_futures=True)

    @staticmethod
    def _start(request: Request, action: Callable[..., Any], kwargs: dict[str, Any]) -> Any:
        if request.caller_gone:
            raise _CallerGone()
        with calling(request.caller):
            return action(**kwargs)

    @staticmethod
    def _stopping(name: str) -> RuntimeDispatchError:
        return RuntimeDispatchError("RUNTIME_STOPPING", f"Runtime is stopping, action was not started: {name}")
