"""Composition root and public API of the services for agents."""
from __future__ import annotations

import logging
from typing import Any

from lib.configuration import Configuration
from lib.office import DATA_OFFICE, OfficeFiles
from lib.runtime import current_caller
from lib.service_client import ServiceClient, forum_requests, mail_requests, memory_requests, metrica_requests, office_requests

from .services import AppService, HelpService, SigningService

LOGGER = logging.getLogger(__name__)


class ServicesApplication:
    def __init__(self, configuration: Configuration, manifests: dict[str, Any]) -> None:
        settings = type(configuration)
        client = ServiceClient({
            office_requests.SERVICE: settings.DATA_OFFICE_URL, mail_requests.SERVICE: settings.DATA_SERVICE_URL,
            forum_requests.SERVICE: settings.COMMUNICATION_SERVICE_URL, memory_requests.SERVICE: settings.SILVA_RERUM_URL,
            metrica_requests.SERVICE: settings.METRICA_REGNI_URL,
        })
        self._help_service = HelpService(manifests)
        self._app_service = AppService(manifests, SigningService(OfficeFiles(settings.DATA_OFFICE_DIR, DATA_OFFICE), client))

    def help(self, method_name: str | None = None, flags: dict[str, Any] | None = None,
             module_name: str | None = None) -> dict[str, Any]:
        return self._help_service.help(method_name)

    def execute(self, method_name: str, flags: dict[str, Any] | None = None, module_name: str | None = None) -> dict[str, Any]:
        caller = current_caller()
        LOGGER.info("Starting application.execute method_name=%s account=%s", method_name, caller.account if caller else None)
        return self._app_service.exec(caller.account if caller else None, method_name, flags)
