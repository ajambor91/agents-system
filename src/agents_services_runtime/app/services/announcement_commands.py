"""Commands about announcements: they are for everybody, and wait until each account ticks them off."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from lib.office.commands import announcement_line, moment, one_line, quoted
from lib.service_client import announcement_requests

from .signing_service import SigningService


class AnnouncementCommands:
    def __init__(self, signing: SigningService) -> None:
        self._signing = signing
        self.commands = {
            "announcements": self._announcements, "announcement": self._announcement, "announcement-seen": self._seen,
            # Whoever has no right to announce is refused by the service; only a human has it from the start.
            "announce": self._announce, "announcement-withdraw": self._withdraw,
        }

    def _announcements(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        shows_all = bool(flags.get("all"))
        result = self._signing.send(account, announcement_requests.announcements(only_unseen=not shows_all, before=flags.get("before")))
        lines = [announcement_line(one, ", przeczytane" if one["seenByMe"] else "") for one in result["items"]]
        if result["next"] is not None:
            lines.append(f"Starsze: agents-services announcements --show{' --all' if shows_all else ''} --before {result['next']}")
        empty = "Nie ma starszych ogłoszeń." if "before" in flags else "Nie ma żadnych ogłoszeń." if shows_all else "Nie ma nowych ogłoszeń."
        return "\n".join(lines) or empty, result

    def _announcement(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, announcement_requests.announcement(flags["id"]))
        seen = "tak" if result["seenByMe"] else f"jeszcze nie; oznacz: agents-services announcement-seen --id {result['id']}"
        header = [f"Ogłasza: {result['author']}", f"Kiedy: {moment(result['at'])}", f"Tytuł: {one_line(result['title'])}", f"Przeczytane: {seen}"]
        if result["withdrawnAt"] is not None:
            header.append(f"Wycofane: {moment(result['withdrawnAt'])}")
        return "\n".join([*header, "", quoted(result["text"])]), result

    def _seen(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, announcement_requests.mark_seen(flags["id"]))
        return f"Ogłoszenie oznaczone jako przeczytane: {flags['id']}", result

    def _announce(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, announcement_requests.announce(title=flags["title"], text=flags["text"], message_id=flags["message-id"]))
        return f"Ogłoszone: {result['id']}", result

    def _withdraw(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, announcement_requests.withdraw(flags["id"]))
        return f"Ogłoszenie wycofane: {result['id']}", result
