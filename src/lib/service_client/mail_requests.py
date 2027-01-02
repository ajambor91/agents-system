"""Requests about letters (mail_ministerium)."""
from __future__ import annotations

from .service_request import ServiceRequest

SERVICE = "mail_ministerium"
BOX = "data/mail/box"
SENT = "data/mail/sent"

_HEAD = "id from to subject sentAt seenAt"
_PAGE = f"{{ items {{ {_HEAD} }} next }}"


def box(account: str, *, only_unseen: bool = False, before: str | None = None) -> ServiceRequest:
    """A page of letters without their texts; before: the `next` of the page already seen."""
    return ServiceRequest(SERVICE, "read", f"{BOX}/{account}",
                          "query($account: String!, $onlyUnseen: Boolean!, $before: ID) "
                          f"{{ box(account: $account, onlyUnseen: $onlyUnseen, before: $before) {_PAGE} }}",
                          {"account": account, "onlyUnseen": only_unseen, "before": before})


def sent(account: str, *, before: str | None = None) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", f"{SENT}/{account}",
                          f"query($account: String!, $before: ID) {{ sent(account: $account, before: $before) {_PAGE} }}",
                          {"account": account, "before": before})


def letter(account: str, letter_id: str) -> ServiceRequest:
    """From the account's box, or sent by it: a letter's id begins with its sender."""
    branch = SENT if letter_id.startswith(f"{account}:") else BOX
    return ServiceRequest(SERVICE, "read", f"{branch}/{account}", f"query($id: ID!) {{ letter(id: $id) {{ {_HEAD} text }} }}", {"id": letter_id})


def send(to: str, *, subject: str, text: str, message_id: str) -> ServiceRequest:
    """The sender is not named: the service takes it from the seal. The same message_id never makes a second letter."""
    return ServiceRequest(SERVICE, "append", f"{BOX}/{to}",
                          "mutation($to: String!, $subject: String!, $text: String!, $clientMessageId: ID!) "
                          f"{{ sendLetter(to: $to, subject: $subject, text: $text, clientMessageId: $clientMessageId) {{ {_HEAD} }} }}",
                          {"to": to, "subject": subject, "text": text, "clientMessageId": message_id})


def mark_seen(account: str, letter_id: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "change", f"{BOX}/{account}", "mutation($id: ID!) { markLetterSeen(id: $id) }", {"id": letter_id})
