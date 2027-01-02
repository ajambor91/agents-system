"""Signs with the key of the account that asked. The agents never see their keys."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from lib.authorization import RECORD, SigningKey, seal
from lib.office import OfficeFiles
from lib.service_client import ServiceClient, ServiceError, ServiceRequest

AGENT_KEYS = "agents"


class SigningService:
    def __init__(self, files: OfficeFiles, client: ServiceClient) -> None:
        self._files = files
        self._client = client

    def send(self, account: str, request: ServiceRequest) -> Any:
        return self._client.send(request, account, self._key(account))

    def seal_record(self, account: str, record: Mapping[str, Any]) -> dict[str, str]:
        """A signature that stays with what the account wrote."""
        return seal(RECORD, dict(record), self._key(account))

    def _key(self, account: str) -> SigningKey:
        """Read each time, so a new or withdrawn one works at once."""
        try:
            return self._files.signing_key(account, AGENT_KEYS)
        except FileNotFoundError as exc:
            raise ServiceError("UNKNOWN_KEY", f"no key of {account}") from exc
