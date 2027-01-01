from __future__ import annotations

import http.client
import json
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlsplit

from lib.authorization import REQUEST, Refused, SigningKey, seal, sha256_hex

from .errors import ServiceError
from .service_request import ServiceRequest

SEAL_HEADER = "x-agents-seal"
MAX_ANSWER_BYTES = 8 * 1024 * 1024


class ServiceClient:
    LIFETIME_SECONDS = 60

    def __init__(self, addresses: Mapping[str, str], *, timeout: float = 15, clock: Callable[[], float] = time.time) -> None:
        """addresses: service name -> http://host:port."""
        self._addresses = dict(addresses)
        self._timeout = timeout
        self._clock = clock

    def send(self, request: ServiceRequest, subject: str, key: SigningKey) -> Any:
        """The value of the request's one field, or ServiceError. Never repeats a request by itself."""
        body = json.dumps({"query": request.query, "variables": dict(request.variables)}, ensure_ascii=False).encode("utf-8")
        now = int(self._clock())
        document = {
            "subject": subject, "aud": request.service, "action": request.action, "resource": request.resource,
            "bodySha256": sha256_hex(body), "operationId": str(uuid.uuid4()), "sessionId": None,
            "iat": now, "exp": now + self.LIFETIME_SECONDS,
        }
        try:
            sealed = json.dumps(seal(REQUEST, document, key))
        except Refused as exc:
            # A name typed by somebody went into the resource and does not fit there.
            raise ServiceError(exc.code, str(exc)) from exc
        answer = self._post(request, body, sealed)
        errors = answer.get("errors")
        if errors:
            raise ServiceError(str(errors[0].get("extensions", {}).get("code", "INTERNAL")), str(errors[0].get("message", "")))
        [value] = answer["data"].values()
        return value

    def _post(self, request: ServiceRequest, body: bytes, sealed: str) -> dict[str, Any]:
        service = request.service
        address = urlsplit(self._addresses[service])
        connection = http.client.HTTPConnection(address.hostname or "", address.port, timeout=self._timeout)
        try:
            try:
                connection.connect()
            except OSError as exc:
                raise ServiceError("SERVICE_UNAVAILABLE", f"{service} does not answer at {self._addresses[service]}") from exc
            try:
                connection.request("POST", "/graphql", body, {"Content-Type": "application/json", SEAL_HEADER: sealed})
                answer = json.loads(connection.getresponse().read(MAX_ANSWER_BYTES))
                if not isinstance(answer, dict) or not (answer.get("errors") or isinstance(answer.get("data"), dict)):
                    raise ValueError("not a GraphQL answer")
                return answer
            except (OSError, http.client.HTTPException, ValueError) as exc:
                # The request was sent, so the deed may have been done; under the action read nothing can happen twice.
                code = "SERVICE_UNAVAILABLE" if request.action == "read" else "UNKNOWN_OUTCOME"
                raise ServiceError(code, f"{service} broke off") from exc
        finally:
            connection.close()
