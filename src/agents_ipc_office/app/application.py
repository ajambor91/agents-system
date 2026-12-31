"""Composition root and public API of the IPC office."""
from __future__ import annotations

import logging
from typing import Any

from lib.configuration import Configuration

from .services import AppService, HelpService, OfficeService

LOGGER = logging.getLogger(__name__)


class IpcOfficeApplication:
    def __init__(self, configuration: Configuration, manifests: dict[str, Any] | None = None) -> None:
        settings = type(configuration)
        self._help_service = HelpService(manifests)
        self._app_service = AppService(OfficeService(settings.IPC_OFFICE_DIR), settings.USER_SYSTEM)

    def help(self, method_name: str | None = None, flags: dict[str, Any] | None = None,
             module_name: str | None = None) -> dict[str, Any]:
        return self._help_service.help(method_name)

    def execute(self, method_name: str, flags: dict[str, Any] | None = None, module_name: str | None = None) -> dict[str, Any]:
        LOGGER.info("Starting application.execute method_name=%s", method_name)
        return self._app_service.exec(method_name, flags)
