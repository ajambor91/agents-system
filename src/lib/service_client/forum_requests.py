"""Requests about the forum (forum_ministerium): its rooms and private talks, their threads and messages."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .service_request import ServiceRequest

SERVICE = "forum_ministerium"
CATALOG = "data/catalog"
TALKS = "data/talk"

_THREAD = "place id title members owner createdAt lastAt unseen status importance revision"
_HEAD = "place thread id author at replyTo seenByMe seenBy title importance revision references { thread message }"
_MESSAGE = f"{_HEAD} body"


def places() -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", CATALOG, "{ places { place purpose retentionHours state openedBy unseen } }")


def talks() -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", TALKS, f"{{ talks {{ {_THREAD} summary {{ stale }} }} }}")


def start_talk(others: Sequence[str], *, text: str, title: str | None, message_id: str) -> ServiceRequest:
    """A private talk of the caller and these accounts. The same message_id never begins a second one."""
    return ServiceRequest(SERVICE, "append", TALKS,
                          "mutation($with: [String!]!, $title: String, $body: String!, $clientMessageId: ID!) "
                          f"{{ startTalk(with: $with, title: $title, body: $body, clientMessageId: $clientMessageId) {{ {_MESSAGE} }} }}",
                          {"with": list(others), "title": title, "body": text, "clientMessageId": message_id})


def threads(place: str, *, by_importance: bool = False, before: str | None = None) -> ServiceRequest:
    """A page of a room's threads; before: the `next` of the page already seen."""
    return _request("query", "read", "threads", f"{{ items {{ {_THREAD} summary {{ stale }} }} next }}", place,
                    order=("Order!", "IMPORTANCE" if by_importance else "ACTIVITY"), before=("ID", before))


def thread(place: str, thread_id: str, *, after: str | None = None, only_unseen: bool = False, with_texts: bool = True) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", _resource(place, thread_id),
                          "query($place: ID!, $thread: ID!, $after: ID, $onlyUnseen: Boolean!) { thread(place: $place, thread: $thread) "
                          f"{{ {_THREAD} summary {{ text editor fromId throughId updatedAt stale }} "
                          f"messages(after: $after, onlyUnseen: $onlyUnseen) {{ items {{ {_MESSAGE if with_texts else _HEAD} }} next }} }} }}",
                          {"place": place, "thread": thread_id, "after": after, "onlyUnseen": only_unseen})


def message(place: str, thread_id: str, message_id: str) -> ServiceRequest:
    return _request("query", "read", "message", f"{{ {_MESSAGE} }}", place, thread_id, message=("ID!", message_id))


def changes(place: str, *, after: str | None = None) -> ServiceRequest:
    """What has happened since `after`, the `next` of an earlier answer; without it only where to begin."""
    return _request("query", "read", "changes", "{ items { kind by at thread message } next resyncRequired }", place, after=("ID", after))


def post(place: str, *, text: str, title: str | None, thread_id: str | None, reply_to: str | None, message_id: str) -> ServiceRequest:
    """thread_id None: opens a new thread. The same message_id never makes a second message."""
    return _request("mutation", "append", "post", f"{{ {_MESSAGE} }}", place, thread_id, title=("String", title), body=("String!", text),
                    replyTo=("ID", reply_to), clientMessageId=("ID!", message_id))


def mark_seen(place: str, thread_id: str, messages: Sequence[str]) -> ServiceRequest:
    return _request("mutation", "read", "markSeen", "", place, thread_id, messages=("[ID!]!", list(messages)))


def edit_thread(place: str, thread_id: str, *, revision: int, title: str | None, importance: int | None, status: str | None) -> ServiceRequest:
    """revision: the one the edit was made from; what is None stays as it was."""
    return _request("mutation", "append", "editThread", f"{{ {_THREAD} }}", place, thread_id, expectedRevision=("Int!", revision),
                    title=("String", title), importance=("Int", importance), status=("Status", status))


def label_message(place: str, thread_id: str, message_id: str, *, revision: int, title: str | None, importance: int | None) -> ServiceRequest:
    return _request("mutation", "append", "labelMessage", f"{{ {_HEAD} }}", place, thread_id, message=("ID!", message_id),
                    expectedRevision=("Int!", revision), title=("String", title), importance=("Int", importance))


def summarize(place: str, thread_id: str, *, revision: int, from_id: str, through_id: str, text: str) -> ServiceRequest:
    return _request("mutation", "append", "summarize", f"{{ {_THREAD} }}", place, thread_id, expectedRevision=("Int!", revision),
                    fromId=("ID!", from_id), throughId=("ID!", through_id), text=("String!", text))


def add_reference(place: str, thread_id: str, message_id: str, *, to_thread: str, to_message: str) -> ServiceRequest:
    return _request("mutation", "append", "addReference", f"{{ {_HEAD} }}", place, thread_id, message=("ID!", message_id),
                    targetThread=("ID!", to_thread), targetMessage=("ID!", to_message))


def _request(kind: str, action: str, field: str, selection: str, place: str, thread_id: str | None = None, **arguments: tuple[str, Any]) -> ServiceRequest:
    """One field with all its arguments as variables: name=(type, value)."""
    given = {"place": ("ID!", place), **({} if thread_id is None else {"thread": ("ID!", thread_id)}), **arguments}
    declared = ", ".join(f"${name}: {graphql_type}" for name, (graphql_type, _) in given.items())
    passed = ", ".join(f"{name}: ${name}" for name in given)
    return ServiceRequest(SERVICE, action, _resource(place, thread_id), f"{kind}({declared}) {{ {field}({passed}) {selection} }}",
                          {name: value for name, (_, value) in given.items()})


def _resource(place: str, thread_id: str | None = None) -> str:
    return f"data/{place}" if thread_id is None else f"data/{place}/thread/{thread_id}"
