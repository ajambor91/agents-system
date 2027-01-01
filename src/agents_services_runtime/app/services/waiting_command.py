"""One look at everything that waits for an account, for instance at the beginning of a session."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from lib.service_client import ServiceError, announcement_requests, explain, forum_requests, mail_requests

from .signing_service import SigningService

# A service is away for a while; what the others hold can still be told.
SILENT = ("SERVICE_UNAVAILABLE", "DATABASE_UNAVAILABLE", "COMMUNICATION_UNAVAILABLE", "OFFICE_UNAVAILABLE")


class WaitingCommand:
    def __init__(self, signing: SigningService) -> None:
        self._signing = signing
        self.commands = {"waiting": self._waiting}

    def _waiting(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        """result: for each part how much there is new, and None when nobody knows."""
        lines, result = [], {}
        for name, look in {"Listy": self._letters, "Ogłoszenia": self._announcements, "Izby": self._rooms, "Rozmowy prywatne": self._talks}.items():
            try:
                result[name], line = look(account)
            except ServiceError as exc:
                if exc.code not in SILENT:
                    raise
                result[name], line = None, f"nie wiadomo. {explain(exc)}"
            if result[name] != 0:
                lines.append(f"{name}: {line}")
        return "\n".join(lines) or "Nic nowego.", result

    def _letters(self, account: str) -> tuple[int, str]:
        return self._page(self._signing.send(account, mail_requests.box(account, only_unseen=True)), "agents-services inbox --show")

    def _announcements(self, account: str) -> tuple[int, str]:
        return self._page(self._signing.send(account, announcement_requests.announcements(only_unseen=True)), "agents-services announcements --show")

    def _rooms(self, account: str) -> tuple[int, str]:
        return self._places(self._signing.send(account, forum_requests.places()), "agents-services threads --place IZBA")

    def _talks(self, account: str) -> tuple[int, str]:
        return self._places(self._signing.send(account, forum_requests.talks()), "agents-services thread --place ROZMOWA --unseen")

    @staticmethod
    def _page(page: Mapping[str, Any], command: str) -> tuple[int, str]:
        count = len(page["items"])
        return count, f"{'co najmniej ' if page['next'] else ''}{count}. Zobacz: {command}"

    @staticmethod
    def _places(places: list[Mapping[str, Any]], command: str) -> tuple[int, str]:
        news = [f"{place['place']} ({place['unseen']})" for place in places if place["unseen"]]
        return sum(place["unseen"] for place in places), f"{', '.join(news)}. Zobacz: {command}"
