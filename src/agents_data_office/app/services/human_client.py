"""Speaks to the services in the human's name."""
from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from lib.office import OfficeError, OfficeFiles
from lib.service_client import ServiceClient, ServiceRequest

from .keys_service import HUMAN, HUMAN_KEYS


class HumanClient:
    def __init__(self, files: OfficeFiles, client: ServiceClient, *, effective_uid: Callable[[], int] = os.geteuid) -> None:
        self._files = files
        self._client = client
        self._effective_uid = effective_uid

    def ask(self, request: ServiceRequest) -> Any:
        """Sealed with the human's key, which only root can read."""
        if self._effective_uid() != 0:
            raise OfficeError("O tym rozstrzyga człowiek: uruchom to polecenie przez sudo")
        return self._client.send(request, HUMAN, self._files.signing_key(HUMAN, HUMAN_KEYS))
