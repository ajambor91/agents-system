"""Judge every request of one runtime by AUTHORIZATION_CONTRACT.md."""

from __future__ import annotations

import logging
import pwd
import time
from collections.abc import Callable, Mapping
from typing import Any

from lib.authorization import (ATTESTATION, AUTHORIZATION, ConfigurationInvalid, KeyRegistry, Question, Refused,
                               ReplayGuard, check_delivery, decide, is_subject, open_seal)
from lib.office import OfficeFiles
from lib.runtime import AbstractRuntimeGate, Caller, MAIN_RUNTIME, PeerCredentials, Request, RuntimeDispatchError

from .call_attestor import CallAttestor
from .requested_resource import payload_sha256, requested_resource

LOGGER = logging.getLogger(__name__)
ACTION = "call"


class IpcGate(AbstractRuntimeGate):
    """The caller is the account the kernel reports, or the one an attesting runtime saw.

    Rules (hard barrier, basic rights) are read once, here: a gate that does not
    understand them raises ConfigurationInvalid and the runtime does not start.
    Keys, bans and grants are read for every request, so a change works at once.
    """

    def __init__(
        self,
        runtime_name: str,
        office: OfficeFiles,
        *,
        attesting_accounts: Mapping[str, str] | None = None,
        attestor: CallAttestor | None = None,
        clock: Callable[[], float] = time.time,
        account_of: Callable[[int], str] = lambda uid: pwd.getpwuid(uid).pw_name,
    ) -> None:
        """attesting_accounts: runtime name -> account its process runs on, for runtimes that may speak for others."""
        self._runtime_name = runtime_name
        self._office = office
        self._attesting_accounts = dict(attesting_accounts or {})
        self._attestor = attestor
        self._clock = clock
        self._account_of = account_of
        try:
            self._rules = office.rules()
            office.keys()
            office.bans()
        except FileNotFoundError as exc:
            raise ConfigurationInvalid(
                f"{exc.filename} is missing; create the IPC office: sudo asystem office init --run") from exc
        self._replays = ReplayGuard(int(clock()))
        if not self._rules.barrier.enabled:
            LOGGER.warning("The hard barrier is off: runtime=%s rules=%s", runtime_name, office.directory)

    @classmethod
    def for_runtime(cls, configuration: Any, runtime_name: str) -> IpcGate:
        """The gate of an installed runtime; only the main runtime speaks for its callers."""
        settings = type(configuration)
        office = OfficeFiles(settings.IPC_OFFICE_DIR)
        return cls(
            runtime_name, office,
            attesting_accounts={} if runtime_name == MAIN_RUNTIME else {MAIN_RUNTIME: settings.USER_SYSTEM},
            attestor=CallAttestor(MAIN_RUNTIME, office) if runtime_name == MAIN_RUNTIME else None,
        )

    def admit(self, request: Request) -> Caller:
        asked: dict[str, Any] = {"runtime": self._runtime_name}
        try:
            return self._admit(request, asked)
        except Refused as refused:
            LOGGER.warning("Refused: code=%s asked=%s request_id=%s", refused.code, asked, request.request_id)
            # The code stays in the message: the next runtime passes on only the message.
            raise RuntimeDispatchError(refused.code, f"{refused.code}: {refused}", details=asked) from refused
        except (ConfigurationInvalid, OSError) as exc:
            LOGGER.error("The IPC office cannot be read, refusing: %s", exc)
            raise RuntimeDispatchError("OFFICE_UNAVAILABLE", "The IPC office cannot be read") from exc

    def _admit(self, request: Request, asked: dict[str, Any]) -> Caller:
        now = int(self._clock())
        caller = self._direct_caller(request.peer)
        asked["subject"] = caller.account
        resource = asked["resource"] = requested_resource(self._runtime_name, request.payload)
        keys = self._office.keys()

        attestation = None
        sealed = request.metadata.get("attestation") if isinstance(request.metadata, Mapping) else None
        if sealed is not None:
            attestation, caller = self._attested_caller(sealed, caller, resource, request.payload, keys, now)
            asked.update(subject=caller.account, via=caller.via)

        decision = decide(
            Question(subject=caller.account, action=ACTION, resource=resource),
            barrier=self._rules.barrier, basic_rights=self._rules.basic_rights, bans=self._office.bans(),
            authorizations=self._authorizations(caller.account, keys, now, asked),
        )
        if decision.reservation_required:
            raise Refused("RESERVATION_REQUIRED", "This right has a limit of uses, which runtimes cannot reserve")
        if attestation is not None:
            self._replays.claim(attestation, now)
        LOGGER.debug("Admitted: asked=%s source=%s grant=%s", asked, decision.source, decision.grant_id)
        return caller

    def _direct_caller(self, peer: PeerCredentials | None) -> Caller:
        if peer is None:
            raise Refused("NO_RIGHT", "The caller's account is unknown")
        try:
            account = self._account_of(peer.uid)
        except KeyError as exc:
            raise Refused("NO_RIGHT", f"No account has uid {peer.uid}") from exc
        return Caller(account=account, uid=peer.uid, forwarder=self._attestor)

    def _attested_caller(self, sealed: Any, direct: Caller, resource: str, payload: Mapping[str, Any],
                         keys: KeyRegistry, now: int) -> tuple[dict[str, Any], Caller]:
        """An attestation that does not hold refuses the request: nobody sends one by accident."""
        opened = open_seal(ATTESTATION, sealed, keys, now)
        document, runtime = opened.document, opened.key.owner
        if self._attesting_accounts.get(runtime) != direct.account:
            raise Refused("WRONG_SUBJECT", f"{direct.account} may not speak for others as {runtime}")
        check_delivery(document, aud=self._runtime_name, body_sha256=payload_sha256(payload))
        if (document["action"], document["resource"]) != (ACTION, resource):
            raise Refused("BODY_MISMATCH", "The attestation names another command")
        return document, Caller(account=document["subject"], uid=document["uid"], via=runtime, forwarder=self._attestor)

    def _authorizations(self, account: str, keys: KeyRegistry, now: int, asked: dict[str, Any]) -> list[dict[str, Any]]:
        """Grants whose seal holds. A broken or expired one gives nothing and is named in the refusal."""
        if not is_subject(account):
            return []
        valid, ignored = [], {}
        for name, sealed in self._office.grants(account):
            try:
                valid.append(open_seal(AUTHORIZATION, sealed, keys, now).document)
            except Refused as refused:
                ignored[name.removesuffix(".json")] = refused.code
        if ignored:
            asked["ignored_authorizations"] = ignored
        return valid
