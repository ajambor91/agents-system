"""Founding the data office; its keys: the office's, the human's and one for every agent."""
from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any

from lib.authorization import BasicRight, PublicKey, SigningKey, is_subject
from lib.office import OfficeError, OfficeFiles, OfficeStorage

from .service_secrets import ServiceSecrets

OFFICE_KEY = "office"
# The human at this machine. Only root can read this key.
HUMAN = "root"
HUMAN_KEYS = "human"
# Readable by the process that signs for the agents, never by the agents.
AGENT_KEYS = "agents"
OWN_BRANCH = "data/office"

DEFAULT_RULES: dict[str, Any] = {
    "hard_barrier": {"enabled": False, "rules": []},
    "basic_rights": [
        # Whoever may manage data/office by this file decides about rights; no grant can give that.
        {"subject": HUMAN, "actions": ["read", "manage"], "scope": "subtree", "resource": OWN_BRANCH},
        {"subject": "*", "actions": ["read", "append", "change"], "scope": "exact", "resource": f"{OWN_BRANCH}/applications/{{subject}}"},
        {"subject": "*", "actions": ["read"], "scope": "exact", "resource": f"{OWN_BRANCH}/rights/{{subject}}"},
        # Anybody may write to anybody; everybody reads only their own box and what they sent.
        {"subject": "*", "actions": ["append"], "scope": "subtree", "resource": "data/mail/box"},
        {"subject": "*", "actions": ["read", "change"], "scope": "exact", "resource": "data/mail/box/{subject}"},
        {"subject": "*", "actions": ["read"], "scope": "exact", "resource": "data/mail/sent/{subject}"},
        # Rooms are opened by the human. An agent may be given this right like any other, and nothing else has to change.
        {"subject": HUMAN, "actions": ["append", "change"], "scope": "subtree", "resource": "data/catalog"},
        # Everybody sees what rooms there are, and talks in the public ones.
        {"subject": "*", "actions": ["read"], "scope": "exact", "resource": "data/catalog"},
        {"subject": "*", "actions": ["read", "append"], "scope": "subtree", "resource": "data/market"},
        # Anybody may begin a private talk; who belongs to which is known to the forum alone.
        {"subject": "*", "actions": ["read", "append"], "scope": "subtree", "resource": "data/talk"},
        # The human announces, and everybody reads.
        {"subject": HUMAN, "actions": ["append", "change"], "scope": "exact", "resource": "data/announcement"},
        {"subject": "*", "actions": ["read"], "scope": "exact", "resource": "data/announcement"},
        # Everybody writes down and reads what is their own. No operation of silva_rerum_cancellaria can name another's memory.
        {"subject": "*", "actions": ["read", "append"], "scope": "subtree", "resource": "data/memory/agent/{subject}"},
    ],
}


class KeysService:
    def __init__(self, files: OfficeFiles, services_account: str, *, clock: Callable[[], float] = time.time,
                 effective_uid: Callable[[], int] = os.geteuid, root_account: str = "root") -> None:
        self._files = files
        self._storage = OfficeStorage(files)
        self._secrets = ServiceSecrets(files.directory)
        self._services_account = services_account
        self._clock = clock
        self._effective_uid = effective_uid
        self._root_account = root_account

    def init(self, *, add_rights: bool = False) -> dict[str, Any]:
        """Create what is missing; what exists is only checked, never overwritten.

        missing_rights: basic rights a new office gives and this one does not. Only the
        human knows whether they were taken away on purpose, so they come only with add_rights.
        """
        self._require_root()
        self._storage.create_directories(HUMAN_KEYS, AGENT_KEYS)
        created = []
        with self._storage.locked():
            if not os.path.lexists(self._files.rules_path):
                self._storage.write_rules(DEFAULT_RULES)
                created.append("rules")
            if not os.path.lexists(self._files.bans_path):
                self._storage.write_bans([])
                created.append("bans")
            if not os.path.lexists(self._files.rooms_path):
                self._storage.write_rooms([])
                created.append("rooms")
            if not os.path.lexists(self._files.keys_path):
                office, human = SigningKey.generate(), SigningKey.generate()
                self._storage.write_keys([office.public("office", self._files.layout.name), human.public("agent", HUMAN)])
                self._storage.write_signing_key(OFFICE_KEY, office, self._root_account)
                self._storage.write_signing_key(HUMAN, human, self._root_account, HUMAN_KEYS)
                created.append("keys")
            if self._secrets.create_missing():
                created.append("passwords")
            self._files.bans(), self._files.rooms(), self._files.keys()
            if created:
                self._journal("init", created=created)
            missing = self._missing_rights()
            if missing and add_rights:
                rules = self._files.rules_document()
                self._storage.write_rules({**rules, "basic_rights": [*rules["basic_rights"], *missing]})
                self._journal("add_rights", basic_rights=missing)
        return {"created": created, "missing_rights": [] if add_rights else missing, "added_rights": missing if add_rights else []}

    def _missing_rights(self) -> list[dict[str, Any]]:
        given = self._files.rules().basic_rights
        return [right for right in DEFAULT_RULES["basic_rights"] if BasicRight.from_mapping(right) not in given]

    def register(self, account: str) -> dict[str, Any]:
        """A key for one agent; from then on the services know it."""
        self._require_root()
        if not is_subject(account) or account == HUMAN:
            raise OfficeError(f"To nie jest konto agenta: {account!r}")
        with self._storage.locked():
            if self._active_key(account) is not None:
                raise OfficeError(f"{account} ma już klucz")
            self._replace_key(account, None, "register")
        return {"account": account}

    def unregister(self, account: str) -> dict[str, Any]:
        """The account's key and every right tied to it die at once."""
        self._require_root()
        with self._storage.locked():
            current = self._active_key(account)
            if current is None or account == HUMAN:
                raise OfficeError(f"{account} nie ma klucza agenta")
            self._storage.write_keys([self._with_state(key, "revoked") if key.owner == account and key.role == "agent" else key
                                      for key in self._files.keys()])
            self._files.key_path(account, AGENT_KEYS).unlink(missing_ok=True)
            self._journal("unregister", account=account)
        return {"account": account}

    def rotate_keys(self, account: str | None, *, stolen: bool) -> dict[str, Any]:
        """A new key of one account, or of the office. stolen: whatever hung on the old one dies at once."""
        self._require_root()
        with self._storage.locked():
            if account is not None and self._active_key(account) is None:
                raise OfficeError(f"{account} nie ma klucza")
            self._replace_key(account, "revoked" if stolen else "retiring", "rotate_keys")
        return {"account": account, "stolen": stolen}

    def _replace_key(self, account: str | None, old_state: str | None, event: str) -> None:
        """account None: the office's key. The public key first: the services then know it before anything is sealed with it."""
        role, owner = ("office", self._files.layout.name) if account is None else ("agent", account)
        keys = [self._with_state(key, old_state or "revoked") if (key.role, key.owner) == (role, owner) and key.state != "revoked" else key
                for key in self._files.keys()]
        new = SigningKey.generate()
        self._storage.write_keys([*keys, new.public(role, owner)])
        if account is None:
            self._storage.write_signing_key(OFFICE_KEY, new, self._root_account)
        elif account == HUMAN:
            self._storage.write_signing_key(HUMAN, new, self._root_account, HUMAN_KEYS)
        else:
            self._storage.write_signing_key(account, new, self._services_account, AGENT_KEYS)
        self._journal(event, account=account, old_key=old_state)

    def _active_key(self, account: str) -> PublicKey | None:
        return next((key for key in self._files.keys() if (key.role, key.owner, key.state) == ("agent", account, "active")), None)

    @staticmethod
    def _with_state(key: PublicKey, state: str) -> PublicKey:
        return PublicKey.from_mapping({**key.to_mapping(), "state": state})

    def _require_root(self) -> None:
        if self._effective_uid() != 0:
            raise OfficeError("O kluczach rozstrzyga człowiek: uruchom to polecenie przez sudo")

    def _journal(self, event: str, **details: Any) -> None:
        self._storage.append_journal({"at": int(self._clock()), "event": event, "by": os.environ.get("SUDO_USER") or "root", **details})
