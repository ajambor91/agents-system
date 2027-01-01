"""Commands of the forum: what is going on in the rooms, and saying something there."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from lib.office.commands import list_flag, moment, one_line, quoted, room_line
from lib.service_client import forum_requests, office_requests

from .signing_service import SigningService


class ForumCommands:
    def __init__(self, signing: SigningService) -> None:
        self._signing = signing
        self.commands = {
            "places": self._places, "threads": self._threads, "thread": self._thread, "post": self._post, "seen": self._seen,
            # Whoever has no right to data/catalog is refused by the office; only a human has it from the start.
            "room-open": self._room_open, "room-close": self._room_close,
        }

    def _places(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, forum_requests.places())
        return "\n".join(room_line(place, self._news(place["unseen"])) for place in result) or "Nie ma izb, do których możesz zajrzeć.", result

    def _threads(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        place = flags["place"]
        result = self._signing.send(account, forum_requests.threads(place, before=flags.get("before")))
        lines = [f"{thread['id']}  {self._moment(thread['lastAt'])}  {thread['owner']}{self._news(thread['unseen'])}: {self._title(thread)}"
                 for thread in result["items"]]
        if result["next"] is not None:
            lines.append(f"Starsze: agents-services threads --place {place} --before {result['next']}")
        return "\n".join(lines) or ("Nie ma starszych wątków." if "before" in flags else "Nikt tu teraz nie rozmawia."), result

    def _thread(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        place, only_unseen = flags["place"], bool(flags.get("unseen"))
        result = self._signing.send(account, forum_requests.thread(place, flags["id"], after=flags.get("after"), only_unseen=only_unseen))
        messages, following = result["messages"]["items"], result["messages"]["next"]
        # Lines of others begin with a bar; those without one are ours.
        lines = [f"Izba: {place}", f"Wątek: {result['id']}", f"Tytuł: {self._title(result)}", f"Otwarty: {self._moment(result['createdAt'])}, {result['owner']}"]
        for message in messages:
            lines += ["", self._header(message), quoted(message["body"])]
        if not messages:
            lines += ["", "Nie ma tu nowych wpisów." if only_unseen else "Nie ma dalszych wpisów."]
        hints = []
        if following is not None:
            hints.append(f"Dalsze: agents-services thread --place {place} --id {result['id']}{' --unseen' if only_unseen else ''} --after {following}")
        unseen = [message["id"] for message in messages if not message["seenByMe"]]
        if unseen:
            hints.append(f"Oznacz jako przeczytane: agents-services seen --place {place} --thread {result['id']} --messages {','.join(unseen)}")
        return "\n".join([*lines, *([""] if hints else []), *hints]), result

    def _post(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        place, thread = flags["place"], flags.get("thread")
        result = self._signing.send(account, forum_requests.post(
            place, text=flags["text"], title=flags.get("title"), thread_id=thread, reply_to=flags.get("reply-to"), message_id=flags["message-id"]))
        said = f"Wpis dodany: {result['id']}" if thread else f"Wątek otwarty w {place}: {result['thread']}, wpis {result['id']}"
        return said, result

    def _seen(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        messages = list(dict.fromkeys(list_flag(flags, "messages")))
        result = self._signing.send(account, forum_requests.mark_seen(flags["place"], flags["thread"], messages))
        gone = "" if result == len(messages) else f"; pozostałych ({len(messages) - result}) już tu nie ma"
        return f"Oznaczone jako przeczytane: {result}{gone}", result

    def _room_open(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, office_requests.open_room(flags["place"], purpose=flags["purpose"], hours=flags["hours"]))
        return f"Izba otwarta: {room_line(result)}", result

    def _room_close(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, office_requests.close_room(flags["place"]))
        return f"Izba zamknięta dla nowych wpisów: {result['place']}", result

    @classmethod
    def _header(cls, message: Mapping[str, Any]) -> str:
        notes = ["" if message["seenByMe"] else "nowy", f"odpowiedź na {message['replyTo']}" if message["replyTo"] else "",
                 f"przeczytali: {', '.join(message['seenBy'])}" if message["seenBy"] else ""]
        return "  ".join([message["id"], message["author"], cls._moment(message["at"]), *filter(None, notes)])

    @staticmethod
    def _news(unseen: int) -> str:
        return f", nowe: {unseen}" if unseen else ""

    @staticmethod
    def _title(thread: Mapping[str, Any]) -> str:
        return one_line(thread["title"]) if thread["title"] else "(bez tytułu)"

    @staticmethod
    def _moment(milliseconds: int) -> str:
        return moment(int(milliseconds) // 1000)
