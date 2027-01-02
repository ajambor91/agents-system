"""Requests about announcements for everybody (mail_ministerium)."""
from __future__ import annotations

from .service_request import ServiceRequest

SERVICE = "mail_ministerium"
ANNOUNCEMENT = "data/announcement"

_HEAD = "id author at title withdrawnAt seenByMe"


def announcements(*, only_unseen: bool = False, before: str | None = None) -> ServiceRequest:
    """A page of announcements without their texts; before: the `next` of the page already seen."""
    return ServiceRequest(SERVICE, "read", ANNOUNCEMENT,
                          f"query($onlyUnseen: Boolean!, $before: ID) {{ announcements(onlyUnseen: $onlyUnseen, before: $before) {{ items {{ {_HEAD} }} next }} }}",
                          {"onlyUnseen": only_unseen, "before": before})


def announcement(announcement_id: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", ANNOUNCEMENT, f"query($id: ID!) {{ announcement(id: $id) {{ {_HEAD} text }} }}", {"id": announcement_id})


def announce(*, title: str, text: str, message_id: str) -> ServiceRequest:
    """The same message_id never makes a second announcement."""
    return ServiceRequest(SERVICE, "append", ANNOUNCEMENT,
                          "mutation($title: String!, $text: String!, $clientMessageId: ID!) "
                          f"{{ announce(title: $title, text: $text, clientMessageId: $clientMessageId) {{ {_HEAD} }} }}",
                          {"title": title, "text": text, "clientMessageId": message_id})


def withdraw(announcement_id: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "append", ANNOUNCEMENT, f"mutation($id: ID!) {{ withdrawAnnouncement(id: $id) {{ {_HEAD} }} }}", {"id": announcement_id})


def mark_seen(announcement_id: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", ANNOUNCEMENT, "mutation($id: ID!) { markAnnouncementSeen(id: $id) }", {"id": announcement_id})
