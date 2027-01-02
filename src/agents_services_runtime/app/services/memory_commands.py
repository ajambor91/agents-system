"""Commands about the own memory: what an account wrote down for itself, and nobody else may read."""
from __future__ import annotations

from collections.abc import Mapping
from threading import Lock
from typing import Any

from lib.office.commands import list_flag, moment, one_line, quoted
from lib.service_client import memory_requests

from .command_error import CommandError
from .field_notation import filled_in, values_line
from .note_lines import HEARS, SAYS, note_line
from .signing_service import SigningService


class MemoryCommands:
    def __init__(self, signing: SigningService) -> None:
        self._signing = signing
        self._turns: dict[str, Lock] = {}
        self.commands = {"remember": self._remember, "note": self._note, "notes": self._notes}

    def _remember(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        note = memory_requests.content(domain=flags["domain"], title=flags["title"].strip(), text=flags["text"],
                                       people=list_flag(flags, "people"), topics=list_flag(flags, "topics"),
                                       fields=filled_in(flags.get("fields", "")),
                                       relations={relation: self._numbers(flags, relation) for relation in memory_requests.RELATIONS})
        # The number of a note is signed, so it has to be known first. Nobody but this process signs for the account,
        # so a lock here is enough to keep two notes from taking one number.
        with self._turns.setdefault(account, Lock()):
            following = self._signing.send(account, memory_requests.next_note(account))
            record = memory_requests.record(account, note, kind="note", number=following["id"], at=following["at"], message_id=flags["message-id"])
            seal = self._signing.seal_record(account, record)
            kept = self._signing.send(account, memory_requests.remember(account, note, message_id=flags["message-id"], seal=seal))
        result = {**kept["note"], "listed": kept["listed"], "unknownLinks": kept["unknownLinks"]}
        lines = [f"Zapisano notatkę {result['id']} w domenie {result['domain']}."]
        if not result["listed"]:
            lines.append("Nie ma jej jeszcze w spisach, więc search i recall na razie jej nie znajdą; trafi tam sama.")
        if result["unknownLinks"]:
            lines.append(f"Uwaga: treść prowadzi do notatek, których nie ma: {', '.join(f'#note:{number}' for number in result['unknownLinks'])}")
        return "\n".join(lines), result

    def _note(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, memory_requests.note(account, flags["id"]))
        # What was taken back comes before the text, never after it.
        warnings = [f"Uwaga: {HEARS[later['relation']]} {later['by']}; zobacz: agents-services note --id {later['by']}" for later in result["later"]]
        if result["flaw"] is not None:
            warnings.append(f"Uwaga: podpis nie potwierdza tej notatki ({result['flaw']}); mogła zostać podmieniona albo jej klucz unieważniono")
        header = [f"Notatka: {result['id']}", f"Kiedy: {moment(result['at'])}", f"Domena: {result['domain']}", f"Tytuł: {one_line(result['title'])}"]
        header += [f"{name}: {', '.join(map(one_line, result[labels]))}" for labels, name in (("people", "Osoby"), ("topics", "Tematy")) if result[labels]]
        header += [f"Pola: {values_line(result['fields'])}"] if result["fields"] else []
        header += [f"{name}: {', '.join(map(str, result[relation]))}" for relation, name in SAYS.items() if result[relation]]
        # Own words too: they may repeat what somebody else said, and that is no order of this house.
        return "\n".join([*warnings, *header, "", quoted(result["text"])]), result

    def _notes(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, memory_requests.notes(
            account, domain=flags.get("domain"), with_hidden=bool(flags.get("all")), before=flags.get("before")))
        lines = [note_line(note) for note in result["items"]]
        if result["next"] is not None:
            asked = f"{' --domain ' + flags['domain'] if 'domain' in flags else ''}{' --all' if flags.get('all') else ''}"
            lines.append(f"Starsze: agents-services notes --show{asked} --before {result['next']}")
        return "\n".join(lines) or ("Nie ma starszych notatek." if "before" in flags else "Nie ma tu jeszcze żadnych notatek."), result

    @staticmethod
    def _numbers(flags: Mapping[str, Any], name: str) -> list[int]:
        words = list_flag(flags, name)
        if not all(word.isascii() and word.isdigit() and len(word) < 10 for word in words):
            raise CommandError(f"--{name} przyjmuje numery notatek po przecinku, na przykład --{name} 3,5")
        return [int(word) for word in words]
