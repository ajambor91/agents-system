"""Requests about the lists of the agents' own memory (metrica_regni_cancellaria). None of them names an account but the one that signs."""
from __future__ import annotations

from collections.abc import Iterable, Mapping

from .memory_requests import MEMORY
from .service_request import ServiceRequest

SERVICE = "metrica_regni_cancellaria"

_HEAD = "id at domain title people topics later { relation by } flaw"
_SAID = f"{{ relation note {{ {_HEAD} }} }}"


def search(account: str, words: str, *, domain: str | None = None, with_hidden: bool = False) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}",
                          "query($words: String!, $domain: String, $withHidden: Boolean!) "
                          f"{{ search(words: $words, domain: $domain, withHidden: $withHidden) {{ items {{ note {{ {_HEAD} }} score from }} through }} }}",
                          {"words": words, "domain": domain, "withHidden": with_hidden})


def recall(account: str, *, domain: str | None = None, fields: Iterable[Mapping[str, str]] = (), person: str | None = None, topic: str | None = None,
           since: int | None = None, until: int | None = None, with_hidden: bool = False, before: int | None = None) -> ServiceRequest:
    """A page of notes that fit all the conditions; fields: of this domain; before: the `next` of the page already seen."""
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}",
                          "query($domain: String, $fields: [FieldValueInput!]!, $person: String, $topic: String, $since: Int, $until: Int, $withHidden: Boolean!, $before: Int) "
                          "{ recall(domain: $domain, fields: $fields, person: $person, topic: $topic, since: $since, until: $until, withHidden: $withHidden, before: $before) "
                          f"{{ items {{ {_HEAD} }} next through }} }}",
                          {"domain": domain, "fields": [dict(field) for field in fields], "person": person, "topic": topic, "since": since, "until": until, "withHidden": with_hidden, "before": before})


def memory_map(account: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}",
                          "{ map { notes hidden skipped domains { name notes last fields { name values { name notes } more } } moreDomains people { items { name notes } more } topics { items { name notes } more } "
                          f"open {{ items {{ {_HEAD} }} more }} through }} }}", {})


def around(account: str, number: int) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", f"{MEMORY}/{account}",
                          f"query($id: Int!) {{ around(id: $id) {{ note {{ {_HEAD} }} says {_SAID} later {_SAID} links {{ {_HEAD} }} "
                          f"linkedFrom {{ {_HEAD} }} moreLinkedFrom letters unknown through }} }}", {"id": number})
