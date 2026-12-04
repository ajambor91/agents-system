"""Composition root and public API of the agents shell."""
from __future__ import annotations

import logging
from typing import Any

from lib.configuration import Configuration
from .policies import CommandPolicy
from .services import AppService, HelpService


LOGGER = logging.getLogger(__name__)


class ShellApplication:
    """help/execute, like the other modules; execute also takes _runtime.

    _runtime is injected by lib.runtime (runtime_context=True) with the
    caller's SO_PEERCRED; it is None when agents_system_cli runs the module
    locally. A client cannot set it: the dispatcher drops a client-sent value.
    """

    _help_service: HelpService
    _app_service: AppService

    def __init__(
        self,
        configuration: Configuration,
        manifests: dict[str, Any] | None = None,
        policy: CommandPolicy | None = None,
    ) -> None:
        self._help_service = HelpService(manifests)
        self._app_service = AppService(policy=policy)

    def help(
        self,
        method_name: str | None = None,
        flags: dict[str, Any] | None = None,
        module_name: str | None = None,
        _runtime: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self._help_service.help(method_name)

    def execute(
        self,
        method_name: str,
        flags: dict[str, Any] | None = None,
        module_name: str | None = None,
        _runtime: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        LOGGER.info("Starting application.execute method_name=%s module_name=%s", method_name, module_name)
        return self._app_service.exec(method_name, flags, _runtime)
