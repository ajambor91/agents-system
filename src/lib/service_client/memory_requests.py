"""Requests about the agents' own memory (silva_rerum). None of them names an account but the one that signs."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from lib.authorization import sha256_hex, to_payload

from .service_request import ServiceRequest

SERVICE = "silva_rerum"
MEMORY = "data/memory/agent"
# What a note may say about earlier ones, by their numbers.
RELATIONS = ("corrects", "replaces", "disputes", "closes")

_HEAD = "id at domain title later { relation by }"


def next_note(account: str) -> ServiceRequest:
    """The number and the time to sign the next note with."""
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}", "{ nextNote { id at } }", {})


def content(*, domain: str, title: str, text: str, relations: Mapping[str, list[int]]) -> dict[str, Any]:
    """What the agent signs. The service writes it down in the same order, so the order belongs to the signature."""
    return {"domain": domain, "title": title, "text": text, **{relation: list(relations.get(relation, ())) for relation in RELATIONS}}


def record(account: str, note: Mapping[str, Any], *, number: int, at: int, message_id: str) -> dict[str, Any]:
    """The document that stays with the note for good."""
    return {"subject": account, "resource": f"{MEMORY}/{account}", "recordId": message_id, "kind": "note", "seq": number, "createdAt": at,
            "bodySha256": sha256_hex(to_payload(dict(note)))}


def remember(account: str, note: Mapping[str, Any], *, message_id: str, seal: Mapping[str, str]) -> ServiceRequest:
    """seal: the sealed record of this very note. The same message_id never makes a second note."""
    relations = "".join(f", ${relation}: [Int!]!" for relation in RELATIONS)
    passed = "".join(f", {relation}: ${relation}" for relation in RELATIONS)
    return ServiceRequest(SERVICE, "append", f"{MEMORY}/{account}",
                          f"mutation($domain: String!, $title: String!, $text: String!{relations}, $clientMessageId: ID!, $seal: Seal!) "
                          f"{{ remember(domain: $domain, title: $title, text: $text{passed}, clientMessageId: $clientMessageId, seal: $seal) {{ {_HEAD} }} }}",
                          {**note, "clientMessageId": message_id, "seal": dict(seal)})


def note(account: str, number: int) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}",
                          f"query($id: Int!) {{ note(id: $id) {{ {_HEAD} text {' '.join(RELATIONS)} flaw }} }}", {"id": number})


def notes(account: str, *, domain: str | None = None, with_hidden: bool = False, before: int | None = None) -> ServiceRequest:
    """A page of notes without their texts; before: the `next` of the page already seen."""
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}",
                          "query($domain: String, $withHidden: Boolean!, $before: Int) "
                          f"{{ notes(domain: $domain, withHidden: $withHidden, before: $before) {{ items {{ {_HEAD} }} next }} }}",
                          {"domain": domain, "withHidden": with_hidden, "before": before})


def memory(account: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}", "{ memory { domains { name purpose notes } missing } }", {})
