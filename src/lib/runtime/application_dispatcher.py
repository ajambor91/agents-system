"""Dispatch requests to the public methods of one application object."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .abstract import AbstractRuntimeDispatcher
from .exceptions import RuntimeDispatchError
from .models import Request

LOGGER = logging.getLogger(__name__)


class ApplicationDispatcher(AbstractRuntimeDispatcher):
    """Run payload["method"] on the application in one worker thread.

    Requests execute one at a time, in order. module_name is ignored. Names
    starting with "_" are never callable through the socket.
    """

    def __init__(self, application: object, *, thread_name: str = "runtime-application") -> None:
        self._application = application
        self._lock = threading.RLock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=thread_name)

    def dispatch(self, request: Request) -> Any:
        method_name = request.payload.get("method")
        kwargs = request.payload.get("kwargs") or {}
        LOGGER.debug("Dispatching runtime request: request_id=%s method=%s", request.request_id, method_name)

        if not isinstance(method_name, str) or method_name.startswith("_"):
            raise RuntimeDispatchError("METHOD_NOT_FOUND", f"Method not available through runtime API: {method_name}")

        action = getattr(self._application, method_name, None)
        if action is None:
            raise RuntimeDispatchError("METHOD_NOT_FOUND", f"Method not found: {method_name}")
        if not callable(action):
            raise RuntimeDispatchError("NOT_CALLABLE", f"Attribute is not callable: {method_name}")

        with self._lock:
            future = self._executor.submit(action, **kwargs)
        try:
            return future.result()
        except Exception as exc:
            LOGGER.exception("Runtime action failed: method=%s", method_name)
            raise RuntimeDispatchError(
                "ACTION_FAILED",
                f"Action failed: {method_name}",
                details={"exception": type(exc).__name__, "message": str(exc)},
            ) from exc

    def shutdown(self, *, wait: bool = True) -> None:
        with self._lock:
            self._executor.shutdown(wait=wait, cancel_futures=True)
