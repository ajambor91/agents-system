"""Requests about the agents' own memory (silva_rerum_cancellaria). None of them names an account but the one that signs."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from lib.authorization import sha256_hex, to_payload

from .service_request import ServiceRequest

SERVICE = "silva_rerum_cancellaria"
MEMORY = "data/memory/agent"
# What a note may say about earlier ones, by their numbers.
RELATIONS = ("corrects", "replaces", "disputes", "closes")

_HEAD = "id at domain title later { relation by }"
_FIELDS = "fields { name isRequired values }"
_DOMAIN = f"name purpose {_FIELDS} isOpen isOwn notes flaw"
_VERSION = f"id at purpose {_FIELDS} isOpen flaw"


def next_note(account: str) -> ServiceRequest:
    """The number and the time to sign the next note with."""
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}", "{ nextNote { id at } }", {})


def content(*, domain: str, title: str, text: str, people: Iterable[str] = (), topics: Iterable[str] = (),
            fields: Iterable[Mapping[str, str]] = (), relations: Mapping[str, list[int]]) -> dict[str, Any]:
    """What the agent signs. The service writes it down in the same order, so the order belongs to the signature."""
    return {"domain": domain, "title": title, "text": text, "people": list(people), "topics": list(topics),
            "fields": [{"name": field["name"], "value": field["value"]} for field in fields],
            **{relation: list(relations.get(relation, ())) for relation in RELATIONS}}


def description(*, name: str, purpose: str, fields: Iterable[Mapping[str, Any]], is_open: bool) -> dict[str, Any]:
    """What the agent signs about a domain of its own; here too the order belongs to the signature."""
    return {"name": name, "purpose": purpose, "fields": [{key: field[key] for key in ("name", "isRequired", "values")} for field in fields], "isOpen": is_open}


def record(account: str, content: Mapping[str, Any], *, kind: str, number: int, at: int, message_id: str) -> dict[str, Any]:
    """The document that stays for good with what was signed; kind: note or domain."""
    return {"subject": account, "resource": f"{MEMORY}/{account}", "recordId": message_id, "kind": kind, "seq": number, "createdAt": at,
            "bodySha256": sha256_hex(to_payload(dict(content)))}


def remember(account: str, note: Mapping[str, Any], *, message_id: str, seal: Mapping[str, str]) -> ServiceRequest:
    """seal: the sealed record of this very note. The same message_id never makes a second note."""
    relations = "".join(f", ${relation}: [Int!]!" for relation in RELATIONS)
    passed = "".join(f", {relation}: ${relation}" for relation in RELATIONS)
    return ServiceRequest(SERVICE, "append", f"{MEMORY}/{account}",
                          f"mutation($domain: String!, $title: String!, $text: String!, $people: [String!]!, $topics: [String!]!, $fields: [FieldValueInput!]!{relations}, $clientMessageId: ID!, $seal: Seal!) "
                          f"{{ remember(domain: $domain, title: $title, text: $text, people: $people, topics: $topics, fields: $fields{passed}, clientMessageId: $clientMessageId, seal: $seal) "
                          f"{{ note {{ {_HEAD} }} listed unknownLinks }} }}",
                          {**note, "clientMessageId": message_id, "seal": dict(seal)})


def note(account: str, number: int) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}",
                          f"query($id: Int!) {{ note(id: $id) {{ {_HEAD} text people topics fields {{ name value }} {' '.join(RELATIONS)} flaw }} }}", {"id": number})


def notes(account: str, *, domain: str | None = None, with_hidden: bool = False, before: int | None = None) -> ServiceRequest:
    """A page of notes without their texts; before: the `next` of the page already seen."""
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}",
                          "query($domain: String, $withHidden: Boolean!, $before: Int) "
                          f"{{ notes(domain: $domain, withHidden: $withHidden, before: $before) {{ items {{ {_HEAD} }} next }} }}",
                          {"domain": domain, "withHidden": with_hidden, "before": before})


def excerpts(account: str, places: Iterable[Mapping[str, Any]] = ()) -> ServiceRequest:
    """places: {"id": a note, "from": where in its text something was found}. Without them only the number of the newest note."""
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}",
                          "query($places: [Place!]!) { excerpts(places: $places) { items { id text flaw } last } }", {"places": [dict(place) for place in places]})


def memory(account: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}", f"{{ memory {{ domains {{ {_DOMAIN} }} last missing missingVersions }} }}", {})



def domain(account: str, name: str) -> ServiceRequest:
    """One domain with the earlier descriptions of it."""
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}",
                          f"query($name: String!) {{ domain(name: $name) {{ domain {{ {_DOMAIN} }} versions {{ {_VERSION} }} }} }}", {"name": name})


def next_version(account: str, name: str) -> ServiceRequest:
    """The number and the time to sign the next description with, and what the domain is now."""
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}",
                          f"query($name: String!) {{ nextVersion(name: $name) {{ id at current {{ {_VERSION} }} }} }}", {"name": name})


def describe(account: str, content: Mapping[str, Any], *, message_id: str, seal: Mapping[str, str]) -> ServiceRequest:
    """seal: the sealed record of this very description. The same one sent again changes nothing."""
    return ServiceRequest(SERVICE, "append", f"{MEMORY}/{account}",
                          "mutation($name: String!, $purpose: String!, $fields: [FieldInput!]!, $isOpen: Boolean!, $clientMessageId: ID!, $seal: Seal!) "
                          "{ describe(name: $name, purpose: $purpose, fields: $fields, isOpen: $isOpen, clientMessageId: $clientMessageId, seal: $seal) "
                          f"{{ version {{ {_VERSION} }} previous {{ {_VERSION} }} similar {{ name purpose isOpen }} }} }}",
                          {**content, "clientMessageId": message_id, "seal": dict(seal)})
