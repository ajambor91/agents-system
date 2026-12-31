"""Dispatch requests to the module instances of the shared runtime."""

from __future__ import annotations

import logging
from typing import Any

from lib.runtime import AbstractRuntimeDispatcher, Request, RequestExecutor, RuntimeDispatchError

from . import InstanceManager

LOGGER = logging.getLogger(__name__)


class RuntimeDispatcher(AbstractRuntimeDispatcher):
    """Run payload["method"] on the instance named by payload["module_name"].

    Every instance has its own worker pool, so requests run concurrently and a
    busy module does not take the workers of another one. Module applications
    keep no state between requests; what must not run together is kept apart by
    the runtime that does the work (agents_manager_runtime, Docker).
    """

    # A turn of an agent holds one worker of agents_system for minutes. Well
    # above the turns the manager runtime admits (ActivityService.MAX_TURNS),
    # so there is always a free worker for help and short commands.
    MAX_WORKERS = 32

    def __init__(self, instance_manager: InstanceManager) -> None:
        self._instance_manager = instance_manager
        self._executors = {
            managed.get_class_name(): RequestExecutor(
                max_workers=self.MAX_WORKERS, thread_name=f"runtime-{managed.get_class_name()}")
            for managed in instance_manager.list_managed_instances()
        }

    def dispatch(self, request: Request) -> Any:
        module_name = request.payload.get("module_name")
        method_name = request.payload["method"]
        kwargs = request.payload.get("kwargs") or {}
        if not isinstance(module_name, str) or not module_name:
            raise RuntimeDispatchError("INVALID_SERVICE", "Request payload field 'module_name' cannot be empty")
        name = f"{module_name}.{method_name}"
        LOGGER.debug("Dispatching runtime request: request_id=%s action=%s argument_names=%s",
                     request.request_id, name, sorted(kwargs))
        if not isinstance(method_name, str) or method_name.startswith("_"):
            raise RuntimeDispatchError("METHOD_NOT_FOUND", f"Method not available through runtime API: {name}")
        if module_name.endswith("_block"):
            raise RuntimeDispatchError("SERVICE_BLOCKED", f"Service is not available through runtime API: {module_name}")
        try:
            instance = self._instance_manager.get(module_name).instance_object
            executor = self._executors[module_name]
        except KeyError as exc:
            raise RuntimeDispatchError("INSTANCE_NOT_FOUND", f"Managed instance not found: {module_name}") from exc
        try:
            action = getattr(instance, method_name)
        except AttributeError as exc:
            raise RuntimeDispatchError("METHOD_NOT_FOUND", f"Method not found: {name}") from exc
        if not callable(action):
            raise RuntimeDispatchError("NOT_CALLABLE", f"Attribute is not callable: {name}")
        return executor.execute(request, name, action, kwargs)

    def shutdown(self, *, wait: bool = True) -> None:
        for executor in self._executors.values():
            executor.shutdown(wait=wait)
