"""Signs a request with the key of the account that asked. The agents never see their keys."""
from __future__ import annotations

from typing import Any

from lib.office import OfficeFiles
from lib.service_client import ServiceClient, ServiceError, ServiceRequest

AGENT_KEYS = "agents"


class SigningService:
    def __init__(self, files: OfficeFiles, client: ServiceClient) -> None:
        self._files = files
        self._client = client

    def send(self, account: str, request: ServiceRequest) -> Any:
        """The key is read each time, so a new or withdrawn one works at once."""
        try:
            key = self._files.signing_key(account, AGENT_KEYS)
        except FileNotFoundError as exc:
            raise ServiceError("UNKNOWN_KEY", f"no key of {account}") from exc
        return self._client.send(request, account, key)
