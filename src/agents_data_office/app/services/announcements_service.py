"""Announcements in the human's name. They lie with the other lasting data, not in the office."""
from __future__ import annotations

from typing import Any

from lib.service_client import announcement_requests

from .human_client import HumanClient


class AnnouncementsService:
    def __init__(self, human: HumanClient) -> None:
        self._human = human

    def list(self, *, before: str | None = None) -> dict[str, Any]:
        """A page, newest first: of everybody, the withdrawn ones too."""
        return self._human.ask(announcement_requests.announcements(before=before))

    def announce(self, *, title: str, text: str, message_id: str) -> dict[str, Any]:
        return self._human.ask(announcement_requests.announce(title=title, text=text, message_id=message_id))

    def withdraw(self, announcement_id: str) -> dict[str, Any]:
        return self._human.ask(announcement_requests.withdraw(announcement_id))
