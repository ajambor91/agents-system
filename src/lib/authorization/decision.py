"""Who may do what: barrier, authorization, ban, basic right, refusal (contract, chapter 5)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .barrier import HardBarrier, actions_of
from .consts import ANYONE, IDENTIFIER, SCOPES, SUBJECT, SUBJECT_PLACEHOLDER
from .exceptions import ConfigurationInvalid, Refused
from .resources import covers, is_resource, is_within


@dataclass(frozen=True, slots=True)
class BasicRight:
    subject: str
    actions: frozenset[str]
    scope: str
    resource: str

    @classmethod
    def from_mapping(cls, entry: Any) -> BasicRight:
        if not isinstance(entry, Mapping) or set(entry) != {"subject", "actions", "scope", "resource"}:
            raise ConfigurationInvalid("A basic right needs exactly: subject, actions, scope, resource")
        _check_subject(entry["subject"], "basic right")
        resource = entry["resource"]
        if not isinstance(resource, str) or not is_resource("/".join(
                "x" if segment == SUBJECT_PLACEHOLDER else segment for segment in resource.split("/"))):
            raise ConfigurationInvalid(f"Basic right: wrong resource {resource!r}")
        if entry["scope"] not in SCOPES:
            raise ConfigurationInvalid(f"Basic right: wrong scope {entry['scope']!r}")
        return cls(subject=entry["subject"], actions=actions_of(entry["actions"], "basic right"),
                   scope=entry["scope"], resource=resource)

    def allows(self, subject: str, action: str, resource: str) -> bool:
        granted = "/".join(subject if segment == SUBJECT_PLACEHOLDER else segment for segment in self.resource.split("/"))
        return self.subject in (ANYONE, subject) and action in self.actions and covers(self.scope, granted, resource)


@dataclass(frozen=True, slots=True)
class Ban:
    """Always covers the whole branch."""

    ban_id: str
    subject: str
    actions: frozenset[str]
    resource: str
    reason: str

    @classmethod
    def from_mapping(cls, entry: Any) -> Ban:
        if not isinstance(entry, Mapping) or set(entry) != {"banId", "subject", "actions", "resource", "reason"}:
            raise ConfigurationInvalid("A ban needs exactly: banId, subject, actions, resource, reason")
        if not isinstance(entry["banId"], str) or not IDENTIFIER.fullmatch(entry["banId"]):
            raise ConfigurationInvalid(f"Ban: wrong banId {entry['banId']!r}")
        _check_subject(entry["subject"], "ban")
        if not is_resource(entry["resource"]):
            raise ConfigurationInvalid(f"Ban: wrong resource {entry['resource']!r}")
        if not isinstance(entry["reason"], str) or not entry["reason"].strip():
            raise ConfigurationInvalid("Ban: needs a reason")
        return cls(ban_id=entry["banId"], subject=entry["subject"], actions=actions_of(entry["actions"], "ban"),
                   resource=entry["resource"], reason=entry["reason"])

    def forbids(self, subject: str, action: str, resource: str) -> bool:
        return self.subject in (ANYONE, subject) and action in self.actions and is_within(resource, self.resource)


@dataclass(frozen=True, slots=True)
class Question:
    subject: str
    action: str
    resource: str
    # Key that sealed the request; None where the kernel names the caller (IPC).
    subject_kid: str | None = None
    body_sha256: str | None = None


@dataclass(frozen=True, slots=True)
class Decision:
    """source: "authorization" or "basic_right"."""

    source: str
    grant_id: str | None = None
    # The grant has a limit of uses: the service must reserve one in the office first.
    reservation_required: bool = False


def decide(question: Question, *, barrier: HardBarrier, basic_rights: Iterable[BasicRight], bans: Iterable[Ban],
           authorizations: Sequence[Mapping[str, Any]] = ()) -> Decision:
    """The decision, or Refused with HARD_BARRIER, BANNED or NO_RIGHT.

    authorizations: documents already opened with open_seal, never ones the caller only sent.
    """
    asked = (question.subject, question.action, question.resource)
    if not is_resource(question.resource):
        raise Refused("NO_RIGHT", "Not a resource")
    rule = barrier.forbidding_rule(*asked)
    if rule is not None:
        raise Refused("HARD_BARRIER", rule.reason)

    standing = [ban for ban in bans if ban.forbids(*asked)]
    standing_ids = {ban.ban_id for ban in standing}
    fitting = [grant for grant in authorizations if _fits(grant, question) and standing_ids <= set(grant["overrides"])]
    if fitting:
        # A grant without a limit first, so that a limited one is not used up needlessly.
        grant = min(fitting, key=lambda item: item["maxUses"] is not None)
        return Decision("authorization", grant["grantId"], grant["maxUses"] is not None)
    if standing:
        raise Refused("BANNED", standing[0].reason)
    if any(right.allows(*asked) for right in basic_rights):
        return Decision("basic_right")
    raise Refused("NO_RIGHT", f"{question.subject} has no right to {question.action} {question.resource}")


def _fits(grant: Mapping[str, Any], question: Question) -> bool:
    return (grant["subject"] == question.subject and grant["subjectKid"] == question.subject_kid
            and question.action in grant["actions"] and covers(grant["scope"], grant["resource"], question.resource)
            and grant["bodySha256"] in (None, question.body_sha256))


def _check_subject(value: Any, where: str) -> None:
    if value != ANYONE and (not isinstance(value, str) or not SUBJECT.fullmatch(value)):
        raise ConfigurationInvalid(f"{where}: wrong subject {value!r}")
