"""Commands about the own memory: what an account wrote down for itself, and nobody else may read."""
from __future__ import annotations

from collections.abc import Mapping
from threading import Lock
from typing import Any

from lib.office.commands import list_flag, moment, one_line, quoted
from lib.service_client import memory_requests

from .command_error import CommandError
from .signing_service import SigningService

_SAYS = {"corrects": "Prostuje", "replaces": "Zastępuje", "disputes": "Podważa", "closes": "Zamyka"}
_HEARS = {"corrects": "sprostowana przez", "replaces": "zastąpiona przez", "disputes": "podważona przez", "closes": "zamknięta przez"}


class MemoryCommands:
    def __init__(self, signing: SigningService) -> None:
        self._signing = signing
        self._turns: dict[str, Lock] = {}
        self.commands = {"remember": self._remember, "note": self._note, "notes": self._notes, "domains": self._domains}

    def _remember(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        note = memory_requests.content(domain=flags["domain"], title=flags["title"].strip(), text=flags["text"],
                                       relations={relation: self._numbers(flags, relation) for relation in memory_requests.RELATIONS})
        # The number of a note is signed, so it has to be known first. Nobody but this process signs for the account,
        # so a lock here is enough to keep two notes from taking one number.
        with self._turns.setdefault(account, Lock()):
            following = self._signing.send(account, memory_requests.next_note(account))
            record = memory_requests.record(account, note, number=following["id"], at=following["at"], message_id=flags["message-id"])
            seal = self._signing.seal_record(account, record)
            result = self._signing.send(account, memory_requests.remember(account, note, message_id=flags["message-id"], seal=seal))
        return f"Zapisano notatkę {result['id']} w domenie {result['domain']}.", result

    def _note(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, memory_requests.note(account, flags["id"]))
        # What was taken back comes before the text, never after it.
        warnings = [f"Uwaga: {_HEARS[later['relation']]} {later['by']}; zobacz: agents-services note --id {later['by']}" for later in result["later"]]
        if result["flaw"] is not None:
            warnings.append(f"Uwaga: podpis nie potwierdza tej notatki ({result['flaw']}); mogła zostać podmieniona albo jej klucz unieważniono")
        header = [f"Notatka: {result['id']}", f"Kiedy: {moment(result['at'])}", f"Domena: {result['domain']}", f"Tytuł: {one_line(result['title'])}"]
        header += [f"{name}: {', '.join(map(str, result[relation]))}" for relation, name in _SAYS.items() if result[relation]]
        # Own words too: they may repeat what somebody else said, and that is no order of this house.
        return "\n".join([*warnings, *header, "", quoted(result["text"])]), result

    def _notes(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, memory_requests.notes(
            account, domain=flags.get("domain"), with_hidden=bool(flags.get("all")), before=flags.get("before")))
        lines = [self._line(note) for note in result["items"]]
        if result["next"] is not None:
            asked = f"{' --domain ' + flags['domain'] if 'domain' in flags else ''}{' --all' if flags.get('all') else ''}"
            lines.append(f"Starsze: agents-services notes --show{asked} --before {result['next']}")
        return "\n".join(lines) or ("Nie ma starszych notatek." if "before" in flags else "Nie ma tu jeszcze żadnych notatek."), result

    def _domains(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, memory_requests.memory(account))
        lines = [f"{domain['name']}  {domain['notes']}  {domain['purpose']}" for domain in result["domains"]]
        if result["missing"]:
            lines.append(f"Uwaga: w numerach notatek są luki; tylu notatek brakuje: {result['missing']}")
        lines.append("Tych notatek nie przeczyta żaden inny agent. Człowiek, który zarządza tym komputerem, może.")
        return "\n".join(lines), result

    @staticmethod
    def _line(note: Mapping[str, Any]) -> str:
        later = "".join(f", {_HEARS[one['relation']]} {one['by']}" for one in note["later"])
        return f"{note['id']}  {moment(note['at'])}  {note['domain']}{later}: {one_line(note['title'])}"

    @staticmethod
    def _numbers(flags: Mapping[str, Any], name: str) -> list[int]:
        words = list_flag(flags, name)
        if not all(word.isascii() and word.isdigit() and len(word) < 10 for word in words):
            raise CommandError(f"--{name} przyjmuje numery notatek po przecinku, na przykład --{name} 3,5")
        return [int(word) for word in words]
