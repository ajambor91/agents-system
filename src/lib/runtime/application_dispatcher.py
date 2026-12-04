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


RUNTIME_CONTEXT_KWARG = "_runtime"


class ApplicationDispatcher(AbstractRuntimeDispatcher):
    """Run payload["method"] on the application in a worker pool.

    With max_workers=1 (the default) requests execute one at a time, in order.
    module_name is ignored. Names starting with "_" are never callable through
    the socket.

    A client-supplied "_runtime" kwarg is always dropped. With
    runtime_context=True the dispatcher passes its own
    _runtime={"peer": {"pid", "uid", "gid"} | None}, taken from SO_PEERCRED.
    """

    def __init__(
        self,
        application: object,
        *,
        thread_name: str = "runtime-application",
        max_workers: int = 1,
        runtime_context: bool = False,
    ) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be at least 1")
        self._application = application
        self._runtime_context = runtime_context
        self._lock = threading.RLock()
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix=thread_name)

    def dispatch(self, request: Request) -> Any:
        method_name = request.payload.get("method")
        kwargs = dict(request.payload.get("kwargs") or {})
        kwargs.pop(RUNTIME_CONTEXT_KWARG, None)
        if self._runtime_context:
            peer = request.peer
            kwargs[RUNTIME_CONTEXT_KWARG] = {"peer": peer.to_dict() if peer is not None else None}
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
