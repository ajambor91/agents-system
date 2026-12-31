"""Requests about letters (app-data)."""
from __future__ import annotations

from .service_request import ServiceRequest

SERVICE = "app-data"
BOX = "data/mail/box"
SENT = "data/mail/sent"

_LETTER = "id from to subject text sentAt seenAt"


def box(account: str, *, only_unseen: bool = False) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", f"{BOX}/{account}",
                          f"query($account: String!, $onlyUnseen: Boolean!) {{ box(account: $account, onlyUnseen: $onlyUnseen) {{ {_LETTER} }} }}",
                          {"account": account, "onlyUnseen": only_unseen})


def sent(account: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "read", f"{SENT}/{account}",
                          f"query($account: String!) {{ sent(account: $account) {{ {_LETTER} }} }}", {"account": account})


def send(to: str, *, subject: str, text: str) -> ServiceRequest:
    """The sender is not named: the service takes it from the seal."""
    return ServiceRequest(SERVICE, "append", f"{BOX}/{to}",
                          "mutation($to: String!, $subject: String!, $text: String!) "
                          f"{{ sendLetter(to: $to, subject: $subject, text: $text) {{ {_LETTER} }} }}",
                          {"to": to, "subject": subject, "text": text})


def open_letter(account: str, letter_id: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "change", f"{BOX}/{account}",
                          f"mutation($id: ID!) {{ openLetter(id: $id) {{ {_LETTER} }} }}", {"id": letter_id})
