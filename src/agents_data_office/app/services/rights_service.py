"""Decisions go to the office's service, sealed with the human's key; what stands is read from the disk, as the services read it."""
from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any

from lib.authorization import AUTHORIZATION, KeyRegistry, Question, Refused, decide, is_resource, open_seal
from lib.office import OfficeError, OfficeFiles
from lib.service_client import ServiceClient, ServiceRequest, office_requests

from .keys_service import HUMAN, HUMAN_KEYS


class RightsService:
    def __init__(self, files: OfficeFiles, client: ServiceClient, *, clock: Callable[[], float] = time.time,
                 effective_uid: Callable[[], int] = os.geteuid) -> None:
        self._files = files
        self._client = client
        self._clock = clock
        self._effective_uid = effective_uid

    def applications(self) -> list[dict[str, Any]]:
        return self._ask(office_requests.applications())

    def approve(self, application_id: str, lifts: list[str]) -> dict[str, Any]:
        return self._ask(office_requests.approve(application_id, lifts))

    def reject(self, application_id: str, reason: str) -> dict[str, Any]:
        return self._ask(office_requests.reject(application_id, reason))

    def grant(self, account: str, *, actions: list[str], resource: str, subtree: bool, days: int, lifts: list[str]) -> dict[str, Any]:
        return self._ask(office_requests.grant(account, actions=actions, resource=resource, scope="subtree" if subtree else "exact",
                                               days=days, lifts=lifts))

    def revoke(self, grant_id: str) -> str:
        return self._ask(office_requests.revoke(grant_id))

    def ban(self, account: str, *, actions: list[str], resource: str, reason: str) -> dict[str, Any]:
        return self._ask(office_requests.ban(account, actions=actions, resource=resource, reason=reason))

    def unban(self, ban_id: str) -> None:
        self._ask(office_requests.unban(ban_id))

    def list(self) -> dict[str, Any]:
        keys = self._files.keys()
        grants, dead = [], []
        for account in self._files.accounts_with_grants():
            valid, ignored = self._grants(account, keys)
            grants += valid
            dead += ignored
        return {
            "hard_barrier": self._files.rules().barrier.enabled, "grants": grants, "dead_grants": dead,
            "bans": [{"banId": ban.ban_id, "subject": ban.subject, "actions": sorted(ban.actions), "resource": ban.resource, "reason": ban.reason}
                     for ban in self._files.bans()],
            "accounts": sorted(key.owner for key in keys if (key.role, key.state) == ("agent", "active")),
        }

    def check(self, account: str, action: str, resource: str) -> dict[str, Any]:
        """What a service would answer now."""
        if not is_resource(resource) or resource.split("/")[0] != self._files.layout.name:
            raise OfficeError(f"To nie jest zasób usług: {resource!r}. Wzór: data/room/sejm")
        rules, keys = self._files.rules(), self._files.keys()
        kid = self._active_kid(account, keys)
        if kid is None:
            return {"allowed": False, "code": "UNKNOWN_KEY", "reason": f"{account} nie ma klucza"}
        try:
            decision = decide(Question(account, action, resource, subject_kid=kid), barrier=rules.barrier, basic_rights=rules.basic_rights,
                              bans=self._files.bans(), authorizations=self._grants(account, keys)[0])
        except Refused as refused:
            return {"allowed": False, "code": refused.code, "reason": str(refused)}
        return {"allowed": True, "source": decision.source, "grant_id": decision.grant_id}

    def _grants(self, account: str, keys: KeyRegistry) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """(grants that work, grants that give nothing with the reason)."""
        valid, dead, kid = [], [], self._active_kid(account, keys)
        for name, sealed in self._files.grants(account):
            try:
                document = open_seal(AUTHORIZATION, sealed, keys, int(self._clock())).document
                if document["subjectKid"] != kid:
                    raise Refused("OTHER_KEY")
                valid.append(document)
            except Refused as refused:
                dead.append({"grant_id": name.removesuffix(".json"), "account": account, "code": refused.code})
        return valid, dead

    @staticmethod
    def _active_kid(account: str, keys: KeyRegistry) -> str | None:
        return next((key.kid for key in keys if (key.role, key.owner, key.state) == ("agent", account, "active")), None)

    def _ask(self, request: ServiceRequest) -> Any:
        if self._effective_uid() != 0:
            raise OfficeError("O prawach rozstrzyga człowiek: uruchom to polecenie przez sudo")
        return self._client.send(request, HUMAN, self._files.signing_key(HUMAN, HUMAN_KEYS))
