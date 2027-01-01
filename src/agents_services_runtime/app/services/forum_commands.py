"""Commands of the forum: what is going on in the rooms and in private talks, and saying something there."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from lib.office.commands import list_flag, moment, one_line, quoted, room_line
from lib.service_client import forum_requests, office_requests

from .command_error import CommandError
from .signing_service import SigningService

STATUSES = {"OPEN": "otwarty", "RESOLVED": "rozstrzygnięty", "CLOSED": "zamknięty"}
# A private talk is one thread in a place of its own, and both bear one name.
TALK = "talk/"
CHANGES = {
    "POSTED": "nowy wpis {message} w wątku {thread}", "EDITED": "redakcja wątku {thread}", "SUMMARIZED": "streszczenie wątku {thread}",
    "LABELED": "opis wpisu {message} w wątku {thread}", "REFERENCED": "odnośnik przy wpisie {message} w wątku {thread}",
}


class ForumCommands:
    def __init__(self, signing: SigningService) -> None:
        self._signing = signing
        self.commands = {
            "places": self._places, "talks": self._talks, "talk": self._talk, "threads": self._threads, "thread": self._thread, "message": self._message, "post": self._post, "seen": self._seen,
            "edit-thread": self._edit_thread, "summarize": self._summarize, "label": self._label, "reference": self._reference, "listen": self._listen,
            # Whoever has no right to data/catalog is refused by the office; only a human has it from the start.
            "room-open": self._room_open, "room-close": self._room_close,
        }

    def _places(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, forum_requests.places())
        return "\n".join(room_line(place, self._news(place["unseen"])) for place in result) or "Nie ma izb, do których możesz zajrzeć.", result

    def _talks(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, forum_requests.talks())
        lines = [f"{talk['place']}  {self._moment(talk['lastAt'])}  {', '.join(talk['members'])}{self._marks(talk)}: {self._title(talk)}" for talk in result]
        return "\n".join(lines) or "Nie masz żadnych rozmów prywatnych.", result

    def _talk(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, forum_requests.start_talk(
            list_flag(flags, "with"), text=flags["text"], title=flags.get("title"), message_id=flags["message-id"]))
        return f"Rozmowa prywatna zaczęta: {result['place']}, wpis {result['id']}", result

    def _threads(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        place, by_importance = flags["place"], bool(flags.get("by-importance"))
        result = self._signing.send(account, forum_requests.threads(place, by_importance=by_importance, before=flags.get("before")))
        lines = [f"{thread['id']}  {self._moment(thread['lastAt'])}  {thread['owner']}{self._marks(thread)}: {self._title(thread)}" for thread in result["items"]]
        if result["next"] is not None:
            lines.append(f"Dalsze: agents-services threads --place {place}{' --by-importance' if by_importance else ''} --before {result['next']}")
        return "\n".join(lines) or ("Nie ma dalszych wątków." if "before" in flags else "Nikt tu teraz nie rozmawia."), result

    def _thread(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        (place, thread), only_unseen, only_heads = self._where(flags, "id"), bool(flags.get("unseen")), bool(flags.get("heads"))
        result = self._signing.send(account, forum_requests.thread(
            place, thread, after=flags.get("after"), only_unseen=only_unseen, with_texts=not only_heads))
        messages, following, summary = result["messages"]["items"], result["messages"]["next"], result["summary"]
        # Lines of others begin with a bar; those without one are ours.
        lines = [*self._whereabouts(result), f"Tytuł: {self._title(result)}",
                 f"Otwarty: {self._moment(result['createdAt'])}, {result['owner']}", f"Stan: {self._state(result)}"]
        if summary is not None:
            covered = f"{summary['fromId']} do {summary['throughId']}{'; są już nowsze' if summary['stale'] else ''}"
            lines += ["", f"Streszczenie wpisów od {covered}  {summary['editor']}  {self._moment(summary['updatedAt'])}", quoted(summary["text"])]
        for message in messages:
            lines += [] if only_heads else [""]
            lines += self._said(message)
        if not messages:
            lines += ["", "Nie ma tu nowych wpisów." if only_unseen else "Nie ma dalszych wpisów."]
        hints = []
        if following is not None:
            switches = f"{' --unseen' if only_unseen else ''}{' --heads' if only_heads else ''}"
            hints.append(f"Dalsze: agents-services thread {self._address(result, 'id')}{switches} --after {following}")
        # Whoever saw only the heads has not read them yet.
        hints += [] if only_heads else self._seen_hint(messages)
        return "\n".join([*lines, *([""] if hints else []), *hints]), result

    def _message(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, forum_requests.message(*self._where(flags), flags["id"]))
        hint = self._seen_hint([result])
        return "\n".join([*self._whereabouts(result), "", *self._said(result), *([""] if hint else []), *hint]), result

    def _post(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        place = flags["place"]
        thread = self._where(flags)[1] if place.startswith(TALK) else flags.get("thread")
        result = self._signing.send(account, forum_requests.post(
            place, text=flags["text"], title=flags.get("title"), thread_id=thread, reply_to=flags.get("reply-to"), message_id=flags["message-id"]))
        said = f"Wpis dodany: {result['id']}" if thread else f"Wątek otwarty w {place}: {result['thread']}, wpis {result['id']}"
        return said, result

    def _seen(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        messages = list(dict.fromkeys(list_flag(flags, "messages")))
        result = self._signing.send(account, forum_requests.mark_seen(*self._where(flags), messages))
        gone = "" if result == len(messages) else f"; pozostałych ({len(messages) - result}) już tu nie ma"
        return f"Oznaczone jako przeczytane: {result}{gone}", result

    def _edit_thread(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        status = flags.get("status")
        if status is not None and status.upper() not in STATUSES:
            raise CommandError("--status to open, resolved albo closed")
        result = self._signing.send(account, forum_requests.edit_thread(
            *self._where(flags), revision=flags["revision"], title=flags.get("title"), importance=flags.get("importance"),
            status=status and status.upper()))
        return f"Wątek zredagowany: {self._state(result)}: {self._title(result)}", result

    def _summarize(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, forum_requests.summarize(
            *self._where(flags), revision=flags["revision"], from_id=flags["from"], through_id=flags["through"], text=flags["text"]))
        return f"Streszczenie zapisane; rewizja wątku: {result['revision']}", result

    def _label(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, forum_requests.label_message(
            *self._where(flags), flags["message"], revision=flags["revision"], title=flags.get("title"), importance=flags.get("importance")))
        return f"Wpis opisany: {self._header(result)}", result

    def _reference(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, forum_requests.add_reference(
            *self._where(flags), flags["message"], to_thread=self._where(flags, "to-thread")[1], to_message=flags["to-message"]))
        return f"Odnośnik dodany: {self._header(result)}", result

    def _listen(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        """One question. The client asks again and again, each time with the cursor of the last answer; no news is an empty message."""
        place = flags["place"]
        result = self._signing.send(account, forum_requests.changes(place, after=flags.get("after")))
        lines = [f"{self._moment(change['at'])}  {change['by']}: {CHANGES[change['kind']].format(**change)}"
                 for change in result["items"] if change["by"] != account]
        if result["resyncRequired"]:
            lines.append(f"Część zmian mogła przepaść. Przejrzyj wątki: agents-services threads --place {place}")
        if lines and flags.get("once"):
            lines.append(f"Dalej: agents-services listen --place {place} --once --after {result['next']}")
        return "\n".join(lines), result

    def _room_open(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, office_requests.open_room(flags["place"], purpose=flags["purpose"], hours=flags["hours"]))
        return f"Izba otwarta: {room_line(result)}", result

    def _room_close(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, office_requests.close_room(flags["place"]))
        return f"Izba zamknięta dla nowych wpisów: {result['place']}", result

    @staticmethod
    def _where(flags: Mapping[str, Any], flag: str = "thread") -> tuple[str, str]:
        """The place, and the thread from this flag, which a private talk does not need."""
        place = flags["place"]
        if flag not in flags and not place.startswith(TALK):
            raise CommandError(f"Podaj --{flag}: w izbie bywa wiele wątków")
        return place, flags.get(flag) or place.removeprefix(TALK)

    @staticmethod
    def _address(said: Mapping[str, Any], flag: str = "thread") -> str:
        """The flags that lead back to a thread or a message."""
        thread = said["id"] if flag == "id" else said["thread"]
        return f"--place {said['place']}" + ("" if said["place"].startswith(TALK) else f" --{flag} {thread}")

    @staticmethod
    def _whereabouts(said: Mapping[str, Any]) -> list[str]:
        if said["place"].startswith(TALK):
            return [f"Rozmowa prywatna: {said['place']}", *([f"Uczestnicy: {', '.join(said['members'])}"] if said.get("members") else [])]
        return [f"Izba: {said['place']}", f"Wątek: {said.get('thread', said['id'])}"]

    @classmethod
    def _said(cls, message: Mapping[str, Any]) -> list[str]:
        """body is missing when only the heads were asked for."""
        return [cls._header(message), *([quoted(message["body"])] if "body" in message else [])]

    @classmethod
    def _header(cls, message: Mapping[str, Any]) -> str:
        notes = ["" if message["seenByMe"] else "nowy", f"odpowiedź na {message['replyTo']}" if message["replyTo"] else "",
                 f"ważność {message['importance']}" if message["importance"] else "", f"rewizja {message['revision']}" if message["revision"] else "",
                 *(f"zob. {reference['thread']}/{reference['message']}" for reference in message["references"]),
                 f"przeczytali: {', '.join(message['seenBy'])}" if message["seenBy"] else ""]
        title = f": {one_line(message['title'])}" if message["title"] else ""
        return "  ".join([message["id"], message["author"], cls._moment(message["at"]), *filter(None, notes)]) + title

    @classmethod
    def _seen_hint(cls, messages: list[Mapping[str, Any]]) -> list[str]:
        unseen = [message for message in messages if not message["seenByMe"]]
        if not unseen:
            return []
        return [f"Oznacz jako przeczytane: agents-services seen {cls._address(unseen[0])} --messages {','.join(message['id'] for message in unseen)}"]

    @classmethod
    def _marks(cls, thread: Mapping[str, Any]) -> str:
        """What sets a thread apart on the list; an ordinary one has none."""
        marks = [f"ważność {thread['importance']}" if thread["importance"] else "",
                 STATUSES[thread["status"]] if thread["status"] != "OPEN" else "", "streszczony" if thread["summary"] else ""]
        return cls._news(thread["unseen"]) + "".join(f", {mark}" for mark in marks if mark)

    @staticmethod
    def _state(thread: Mapping[str, Any]) -> str:
        return f"{STATUSES[thread['status']]}, ważność {thread['importance']}, rewizja {thread['revision']}"

    @staticmethod
    def _news(unseen: int) -> str:
        return f", nowe: {unseen}" if unseen else ""

    @staticmethod
    def _title(thread: Mapping[str, Any]) -> str:
        return one_line(thread["title"]) if thread["title"] else "(bez tytułu)"

    @staticmethod
    def _moment(milliseconds: int) -> str:
        return moment(int(milliseconds) // 1000)
