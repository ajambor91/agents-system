"""Use cases of the IPC office."""
from __future__ import annotations

import os
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from lib.authorization import (AUTHORIZATION, Ban, PublicKey, Question, Refused, SigningKey,
                               decide, is_resource, is_subject, open_seal, seal)
from lib.office import OfficeError, OfficeFiles, OfficeStorage
from lib.runtime import MAIN_RUNTIME


OFFICE = "ipc"
OFFICE_KEY = "office"
ACTION = "call"
DAY_SECONDS = 24 * 3600
MAX_DAYS = 365

DEFAULT_RULES: dict[str, Any] = {
    "hard_barrier": {"enabled": False, "rules": []},
    "basic_rights": [
        {"subject": "root", "actions": [ACTION], "scope": "subtree", "resource": "ipc"},
        {"subject": "*", "actions": [ACTION], "scope": "subtree", "resource": "ipc/main/health_check"},
        {"subject": "*", "actions": [ACTION], "scope": "subtree", "resource": "ipc/main/help"},
        {"subject": "*", "actions": [ACTION], "scope": "exact", "resource": "ipc/main/agents_system/modules"},
        # A command of the shell never gets more rights than the account that sent it.
        {"subject": "*", "actions": [ACTION], "scope": "subtree", "resource": "ipc/agents_shell"},
        # The services judge every request again, by the rights of the data office.
        {"subject": "*", "actions": [ACTION], "scope": "subtree", "resource": "ipc/agents_services_runtime"},
    ],
}


class OfficeService:
    """Everything that changes the office needs root: sudo is how a human proves the decision is theirs."""

    def __init__(self, directory: str | Path, *, clock: Callable[[], float] = time.time,
                 effective_uid: Callable[[], int] = os.geteuid, office_account: str = "root") -> None:
        self._files = OfficeFiles(directory)
        self._storage = OfficeStorage(self._files)
        self._clock = clock
        self._effective_uid = effective_uid
        self._office_account = office_account

    def init(self, runtime_account: str) -> dict[str, Any]:
        """Create what is missing; what exists is only checked, never overwritten."""
        self._require_root()
        self._storage.create_directories()
        created = []
        with self._storage.locked():
            if not self._exists("rules.json"):
                self._storage.write_rules(DEFAULT_RULES)
                created.append("rules")
            if not self._exists("bans.json"):
                self._storage.write_bans([])
                created.append("bans")
            if not self._exists("keys.json"):
                self._new_keys([], runtime_account)
                created.append("keys")
            self._files.rules(), self._files.bans(), self._files.keys()
            if created:
                self._journal("init", created=created)
        return {"created": created}

    def grant(self, account: str, resource: str, days: int, *, subtree: bool = False, lifts: list[str] | None = None) -> dict[str, Any]:
        self._require_root()
        self._check_target(account, resource)
        if type(days) is not int or not 1 <= days <= MAX_DAYS:
            raise OfficeError(f"Podaj liczbę dni od 1 do {MAX_DAYS}")
        overrides = list(dict.fromkeys(lifts or []))
        with self._storage.locked():
            standing = {ban.ban_id: ban for ban in self._bans_near(account, resource)}
            unknown = [ban_id for ban_id in overrides if ban_id not in standing]
            if unknown:
                raise OfficeError(f"Taki zakaz tu nie stoi: {', '.join(unknown)}")
            now = int(self._clock())
            grant_id = self._new_id("g")
            document = {
                "grantId": grant_id, "subject": account, "subjectKid": None, "actions": [ACTION], "resource": resource,
                "scope": "subtree" if subtree else "exact", "origin": "granted", "approvedBy": "human", "requestId": None,
                "overrides": overrides, "bodySha256": None, "maxUses": None, "iat": now, "exp": now + days * DAY_SECONDS,
            }
            self._storage.write_grant(account, grant_id, seal(AUTHORIZATION, document, self._files.signing_key(OFFICE_KEY)))
            self._journal("grant", grant=document)
        return {"grant": document, "still_banned": [self._ban_view(ban) for ban_id, ban in standing.items() if ban_id not in overrides]}

    def revoke(self, grant_id: str) -> dict[str, Any]:
        self._require_root()
        with self._storage.locked():
            for account in self._files.accounts_with_grants():
                if any(name == f"{grant_id}.json" for name, _ in self._files.grants(account)):
                    self._storage.delete_grant(account, grant_id)
                    self._journal("revoke", grant_id=grant_id, account=account)
                    return {"grant_id": grant_id, "account": account}
        raise OfficeError(f"Nie ma prawa o numerze {grant_id}")

    def ban(self, account: str, resource: str, reason: str) -> dict[str, Any]:
        self._require_root()
        self._check_target(account, resource, everybody=True)
        if not isinstance(reason, str) or not reason.strip():
            raise OfficeError("Podaj powód zakazu")
        with self._storage.locked():
            entry = {"banId": self._new_id("b"), "subject": account, "actions": [ACTION], "resource": resource, "reason": reason.strip()}
            self._storage.write_bans([*map(self._ban_view, self._files.bans()), self._ban_view(Ban.from_mapping(entry))])
            self._journal("ban", ban=entry)
        return {"ban": entry}

    def unban(self, ban_id: str) -> dict[str, Any]:
        self._require_root()
        with self._storage.locked():
            bans = self._files.bans()
            kept = [ban for ban in bans if ban.ban_id != ban_id]
            if len(kept) == len(bans):
                raise OfficeError(f"Nie ma zakazu o numerze {ban_id}")
            self._storage.write_bans([self._ban_view(ban) for ban in kept])
            self._journal("unban", ban_id=ban_id)
        return {"ban_id": ban_id}

    def list(self) -> dict[str, Any]:
        """Everything in force, and grants that no longer give anything, with the reason."""
        rules, keys, now = self._files.rules(), self._files.keys(), int(self._clock())
        grants, dead = [], []
        for account in self._files.accounts_with_grants():
            for name, sealed in self._files.grants(account):
                try:
                    grants.append(open_seal(AUTHORIZATION, sealed, keys, now).document)
                except Refused as refused:
                    dead.append({"grant_id": name.removesuffix(".json"), "account": account, "code": refused.code})
        return {"hard_barrier": rules.barrier.enabled, "grants": grants, "dead_grants": dead,
                "bans": [self._ban_view(ban) for ban in self._files.bans()]}

    def check(self, account: str, resource: str) -> dict[str, Any]:
        """What a runtime would answer now."""
        self._check_target(account, resource)
        rules, keys, now = self._files.rules(), self._files.keys(), int(self._clock())
        valid = []
        for _, sealed in self._files.grants(account):
            try:
                valid.append(open_seal(AUTHORIZATION, sealed, keys, now).document)
            except Refused:
                continue
        try:
            decision = decide(Question(account, ACTION, resource), barrier=rules.barrier, basic_rights=rules.basic_rights,
                              bans=self._files.bans(), authorizations=valid)
        except Refused as refused:
            return {"allowed": False, "code": refused.code, "reason": str(refused)}
        return {"allowed": True, "source": decision.source, "grant_id": decision.grant_id}

    def rotate_keys(self, runtime_account: str, *, stolen: bool = False) -> dict[str, Any]:
        """New keys for the office and the main runtime. stolen: the old ones, and every grant they sealed, die at once."""
        self._require_root()
        with self._storage.locked():
            document = self._files.keys()
            old = [PublicKey.from_mapping({**key.to_mapping(), "state": self._retired_state(key, stolen)}) for key in document]
            self._new_keys(old, runtime_account)
            self._journal("rotate_keys", stolen=stolen)
        return {"stolen": stolen}

    @staticmethod
    def _retired_state(key: PublicKey, stolen: bool) -> str:
        # Grants of a retiring office key stay valid until they expire; attestations live for a minute.
        return "retiring" if key.role == "office" and key.state != "revoked" and not stolen else "revoked"

    def _new_keys(self, old: list[PublicKey], runtime_account: str) -> None:
        """Public keys first: a runtime then knows the new key before anything is sealed with it."""
        office, main = SigningKey.generate(), SigningKey.generate()
        self._storage.write_keys([*old, office.public("office", OFFICE), main.public("runtime", MAIN_RUNTIME)])
        self._storage.write_signing_key(OFFICE_KEY, office, self._office_account)
        self._storage.write_signing_key(MAIN_RUNTIME, main, runtime_account)

    def _bans_near(self, account: str, resource: str) -> list[Ban]:
        """Bans that touch any part of the branch being granted."""
        return [ban for ban in self._files.bans() if ban.subject in ("*", account)
                and (f"{resource}/".startswith(f"{ban.resource}/") or f"{ban.resource}/".startswith(f"{resource}/"))]

    def _check_target(self, account: str, resource: str, *, everybody: bool = False) -> None:
        if not is_subject(account) and not (everybody and account == "*"):
            raise OfficeError(f"To nie jest nazwa konta: {account!r}")
        if not is_resource(resource) or resource.split("/")[0] != OFFICE:
            raise OfficeError(f"To nie jest zasób IPC: {resource!r}. Wzór: ipc/main/agents_manager/run/mimir")

    def _require_root(self) -> None:
        if self._effective_uid() != 0:
            raise OfficeError("O prawach rozstrzyga człowiek: uruchom to polecenie przez sudo")

    def _exists(self, name: str) -> bool:
        return os.path.lexists(self._files.directory / name)

    def _journal(self, event: str, **details: Any) -> None:
        self._storage.append_journal({"at": int(self._clock()), "event": event, "by": os.environ.get("SUDO_USER") or "root", **details})

    @staticmethod
    def _new_id(prefix: str) -> str:
        """Long enough never to come twice: a right lifts a ban by its number."""
        return f"{prefix}-{secrets.token_hex(16)}"

    @staticmethod
    def _ban_view(ban: Ban) -> dict[str, Any]:
        return {"banId": ban.ban_id, "subject": ban.subject, "actions": sorted(ban.actions), "resource": ban.resource, "reason": ban.reason}
