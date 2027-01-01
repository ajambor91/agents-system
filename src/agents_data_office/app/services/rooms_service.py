"""Rooms of the forum: the office's service keeps the catalogue, the disk shows it as the services see it."""
from __future__ import annotations

from typing import Any

from lib.office import OfficeFiles
from lib.service_client import office_requests

from .human_client import HumanClient


class RoomsService:
    def __init__(self, files: OfficeFiles, human: HumanClient) -> None:
        self._files = files
        self._human = human

    def list(self) -> list[dict[str, Any]]:
        return self._files.rooms()

    def open(self, place: str, *, purpose: str, hours: int) -> dict[str, Any]:
        return self._human.ask(office_requests.open_room(place, purpose=purpose, hours=hours))

    def close(self, place: str) -> dict[str, Any]:
        return self._human.ask(office_requests.close_room(place))
