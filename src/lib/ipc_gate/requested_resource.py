"""What a runtime request touches: ipc/<runtime>/<module>/<command>/<target>.

  ipc/main/agents_manager/run/mimir           asystem agents run -n mimir
  ipc/agents_manager_runtime/run_agent/mimir  the same command, one runtime further
  ipc/agents_data_backend/docker_up           a runtime of one module has no module segment
  ipc/main/help/agents_manager/run            help has a branch of its own, so everybody may read it
  ipc/main/health_check/is_healthy

A request that names no target asks for the command as such, without the last segment.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from lib.authorization import Refused, is_resource, sha256_hex
from lib.runtime import MAIN_RUNTIME

# The application of the main runtime that passes execute/help on to the named module.
ROUTER = "agents_system"
ROUTER_NAMES = (None, "", ROUTER, "system")
COMMAND_METHODS = ("execute", "help")


def requested_resource(runtime_name: str, payload: Mapping[str, Any]) -> str:
    """Refused NO_RIGHT when the payload is ambiguous or does not name a resource."""
    kwargs = payload.get("kwargs") or {}
    method = payload.get("method")
    segments = ["ipc", runtime_name]
    if method == "help":
        segments.append("help")
    if runtime_name == MAIN_RUNTIME:
        segments.append(_module(payload.get("module_name"), kwargs.get("module_name")))
    if method in COMMAND_METHODS:
        flags = kwargs.get("flags") or {}
        if not isinstance(flags, Mapping):
            raise Refused("NO_RIGHT", "flags must be an object")
        command = kwargs.get("method_name")
        if command not in (None, "") or method == "execute":
            segments.append(_name(command))
        target = flags.get("name") if method == "execute" else None
    else:
        segments.append(_name(method))
        target = kwargs.get("agent_name")
    if target is not None:
        segments.append(target if isinstance(target, str) else "")
    resource = "/".join(segments)
    # A target with a slash would point elsewhere than the application will.
    if (target is not None and "/" in segments[-1]) or not is_resource(resource):
        raise Refused("NO_RIGHT", f"Not a resource: {resource!r}")
    return resource


def payload_sha256(payload: Mapping[str, Any]) -> str:
    """Hash of the payload as the other side will read it. Both sides are this code, so one spelling is enough."""
    received = json.loads(json.dumps(payload, ensure_ascii=False, allow_nan=False))
    return sha256_hex(json.dumps(received, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii"))


def _module(instance: Any, module_name: Any) -> str:
    """The module that will act. The router obeys kwargs.module_name; any other instance ignores it."""
    if instance == ROUTER:
        return ROUTER if module_name in ROUTER_NAMES else _name(module_name)
    if module_name not in (None, "", instance):
        raise Refused("NO_RIGHT", "The request names two different modules")
    return _name(instance)


def _name(value: Any) -> str:
    """Commands are written with "-" or "_"; a ban must not depend on which."""
    if not isinstance(value, str) or not value or "/" in value:
        raise Refused("NO_RIGHT", f"Not a name of a module or command: {value!r}")
    return value.replace("-", "_")
