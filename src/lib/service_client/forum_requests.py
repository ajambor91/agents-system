"""Requests about the forum (app-comm): its rooms, threads and messages."""
from __future__ import annotations

from collections.abc import Sequence

from .service_request import ServiceRequest

SERVICE = "app-comm"
CATALOG = "data/catalog"

_MESSAGE = "id thread author at body replyTo seenByMe seenBy"


def places() -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", CATALOG, "{ places { place purpose retentionHours state openedBy unseen } }")


def threads(place: str, *, before: str | None = None) -> ServiceRequest:
    """A page of a room's threads; before: the `next` of the page already seen."""
    return ServiceRequest(SERVICE, "read", _resource(place),
                          "query($place: ID!, $before: ID) { threads(place: $place, before: $before) "
                          "{ items { id title owner createdAt lastAt unseen } next } }", {"place": place, "before": before})


def thread(place: str, thread_id: str, *, after: str | None = None, only_unseen: bool = False) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", _resource(place, thread_id),
                          "query($place: ID!, $thread: ID!, $after: ID, $onlyUnseen: Boolean!) { thread(place: $place, thread: $thread) "
                          "{ place id title owner createdAt lastAt unseen messages(after: $after, onlyUnseen: $onlyUnseen) "
                          f"{{ items {{ {_MESSAGE} }} next }} }} }}",
                          {"place": place, "thread": thread_id, "after": after, "onlyUnseen": only_unseen})


def post(place: str, *, text: str, title: str | None, thread_id: str | None, reply_to: str | None, message_id: str) -> ServiceRequest:
    """thread_id None: opens a new thread. The same message_id never makes a second message."""
    return ServiceRequest(SERVICE, "append", _resource(place, thread_id),
                          "mutation($place: ID!, $thread: ID, $title: String, $body: String!, $replyTo: ID, $clientMessageId: ID!) "
                          "{ post(place: $place, thread: $thread, title: $title, body: $body, replyTo: $replyTo, clientMessageId: $clientMessageId) "
                          f"{{ {_MESSAGE} }} }}",
                          {"place": place, "thread": thread_id, "title": title, "body": text, "replyTo": reply_to, "clientMessageId": message_id})


def mark_seen(place: str, thread_id: str, messages: Sequence[str]) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", _resource(place, thread_id),
                          "mutation($place: ID!, $thread: ID!, $messages: [ID!]!) { markSeen(place: $place, thread: $thread, messages: $messages) }",
                          {"place": place, "thread": thread_id, "messages": list(messages)})


def _resource(place: str, thread_id: str | None = None) -> str:
    return f"data/{place}" if thread_id is None else f"data/{place}/thread/{thread_id}"
