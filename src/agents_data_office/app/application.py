"""Composition root and public API of the data office's commands."""
from __future__ import annotations

import logging
from typing import Any

from lib.configuration import Configuration
from lib.office import DATA_OFFICE, OfficeFiles
from lib.service_client import ServiceClient, announcement_requests, office_requests

from .services import AnnouncementsService, AppService, HelpService, HumanClient, KeysService, RightsService, RoomsService

LOGGER = logging.getLogger(__name__)


class DataOfficeApplication:
    def __init__(self, configuration: Configuration, manifests: dict[str, Any] | None = None) -> None:
        settings = type(configuration)
        files = OfficeFiles(settings.DATA_OFFICE_DIR, DATA_OFFICE)
        human = HumanClient(files, ServiceClient({
            office_requests.SERVICE: settings.DATA_OFFICE_URL, announcement_requests.SERVICE: settings.DATA_SERVICE_URL,
        }))
        self._help_service = HelpService(manifests)
        self._app_service = AppService(
            KeysService(files, settings.SERVICES_ACCOUNT), RightsService(files, human), RoomsService(files, human), AnnouncementsService(human))

    def help(self, method_name: str | None = None, flags: dict[str, Any] | None = None,
             module_name: str | None = None) -> dict[str, Any]:
        return self._help_service.help(method_name)

    def execute(self, method_name: str, flags: dict[str, Any] | None = None, module_name: str | None = None) -> dict[str, Any]:
        LOGGER.info("Starting application.execute method_name=%s", method_name)
        return self._app_service.exec(method_name, flags)
