"""Commands about the lists of the own memory: a map, searching and picking out. The lists hold no texts, so excerpts come from the memory itself."""
from __future__ import annotations

import datetime
import re
from collections.abc import Iterable, Mapping
from typing import Any

from lib.office.commands import moment, one_line, quoted
from lib.service_client import ServiceError, explain, memory_requests, metrica_requests

from .command_error import CommandError
from .field_notation import filled_in
from .note_lines import HEARS, SAYS, note_line
from .signing_service import SigningService

_NOTE = re.compile(r"(?:#?note:|#)?([1-9][0-9]{0,8})", re.ASCII)
# What GraphQL takes for a number.
_LAST_MOMENT = 2**31 - 1


class MetricaCommands:
    def __init__(self, signing: SigningService) -> None:
        self._signing = signing
        self.commands = {"map": self._map, "search": self._search, "recall": self._recall}

    def _search(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        found = self._signing.send(account, metrica_requests.search(account, flags["text"], domain=flags.get("domain"), with_hidden=bool(flags.get("all"))))
        texts, remark = self._look_inside(account, found["through"], [{"id": item["note"]["id"], "from": item["from"]} for item in found["items"]])
        lines = []
        for item in found["items"]:
            excerpt = texts.get(item["note"]["id"])
            item["excerpt"] = excerpt and excerpt["text"]
            item["note"]["flaw"] = (excerpt and excerpt["flaw"]) or item["note"]["flaw"]
            lines.append(note_line(item["note"], item["note"]["flaw"]))
            if excerpt is not None:
                lines.append(f"    {quoted(excerpt['text'])}")
        if not lines:
            lines.append(f"Nie ma notatki z żadnym z tych słów.{'' if flags.get('all') else ' Zastąpione i zamknięte przeszukuje się z --all.'}")
        return "\n".join([*lines, *remark]), found

    def _recall(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, metrica_requests.recall(
            account, domain=flags.get("domain"), fields=filled_in(flags.get("fields", "")), person=flags.get("person"), topic=flags.get("topic"), since=_time(flags, "since"), until=_time(flags, "until"),
            with_hidden=bool(flags.get("all")), before=flags.get("before")))
        lines = [note_line(note, note["flaw"]) for note in result["items"]] or ["Nie ma takich notatek."]
        if result["next"] is not None:
            lines.append(f"Starsze: to samo polecenie z --before {result['next']}")
        return "\n".join([*lines, *self._look_inside(account, result["through"])[1]]), result

    def _map(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        if ("show" in flags) == ("around" in flags):
            raise CommandError("Podaj --show, a zobaczysz mapę całej pamięci, albo --around NUMER, a zobaczysz sąsiedztwo jednej notatki")
        return self._around(account, flags["around"]) if "around" in flags else self._whole(account)

    def _whole(self, account: str) -> tuple[str, Any]:
        result = self._signing.send(account, metrica_requests.memory_map(account))
        lines = [f"Notatek: {result['notes']}{f', w tym zastąpionych i zamkniętych: {hidden}' if (hidden := result['hidden']) else ''}"]
        known, remark = self._described_domains(account, result["through"])
        for domain in result["domains"]:
            lines.append(f"  {_domain_line(domain, known.get(domain['name']))}")
            lines += [f"    {field['name']}: {_counted(field['values'], field['more'])}" for field in domain["fields"]]
        if result["moreDomains"]:
            lines.append(f"  i jeszcze domen: {result['moreDomains']}; wszystkie: agents-services domains --show")
        for name, groups in (("Osoby", result["people"]), ("Tematy", result["topics"])):
            if groups["items"]:
                lines.append(f"{name}: {_counted(groups['items'], groups['more'])}")
        if result["open"]["items"]:
            lines += ["Sprawy otwarte (operations):", *self._indented(result["open"]["items"])]
            if result["open"]["more"]:
                lines.append(f"  i jeszcze {result['open']['more']}; wszystkie: agents-services recall --domain operations")
        if result["skipped"]:
            lines.append(f"Uwaga: poza spisami zostały notatki, których podpis nie potwierdza; jest ich {result['skipped']}")
        if result["notes"]:
            lines.append("Dalej: agents-services search --text SŁOWA; recall --person OSOBA, --topic TEMAT, --domain DOMENA, --since DZIEŃ")
        return "\n".join([*lines, *remark]), result

    def _around(self, account: str, name: str) -> tuple[str, Any]:
        number = _NOTE.fullmatch(name.strip())
        if number is None:
            raise CommandError("--around przyjmuje numer notatki, na przykład --around 42 albo --around '#note:42'")
        result = self._signing.send(account, metrica_requests.around(account, int(number[1])))
        lines = [note_line(result["note"], result["note"]["flaw"])]
        for relation, title in SAYS.items():
            lines += self._section(title, [said["note"] for said in result["says"] if said["relation"] == relation])
        for relation, title in HEARS.items():
            lines += self._section(title.capitalize(), [said["note"] for said in result["later"] if said["relation"] == relation])
        lines += self._section("Prowadzi do", result["links"])
        lines += self._section("Prowadzą do niej", result["linkedFrom"])
        if result["moreLinkedFrom"]:
            lines.append(f"  i jeszcze {result['moreLinkedFrom']} starszych")
        # Nobody has checked these numbers: they are what the note says.
        lines += [f"Wspomina list: agents-services read --id {letter}" for letter in result["letters"]]
        if result["unknown"]:
            lines.append(f"W spisach nie ma notatek, do których prowadzi: {', '.join(map(str, result['unknown']))}")
        return "\n".join([*lines, *self._look_inside(account, result["through"])[1]]), result

    def _look_inside(self, account: str, through: int, places: Iterable[Mapping[str, Any]] = ()) -> tuple[dict[int, Mapping[str, Any]], list[str]]:
        """(excerpts by the numbers of notes, what to say when the lists may not tell everything). The lists are useful without the memory too."""
        try:
            inside = self._signing.send(account, memory_requests.excerpts(account, places))
        except ServiceError as exc:
            return {}, [f"Nie wiadomo, czy spisy są pełne, a treści teraz nie widać: notatki nie odpowiadają ({exc.code})"]
        return {excerpt["id"]: excerpt for excerpt in inside["items"]}, _behind(through, inside["last"])

    def _described_domains(self, account: str, through: int) -> tuple[dict[str, Mapping[str, Any]], list[str]]:
        """The same with the domains by their names: the lists only know which of them are used."""
        try:
            memory = self._signing.send(account, memory_requests.memory(account))
        except ServiceError as exc:
            return {}, [f"Nie wiadomo, czy spisy są pełne, a opisów domen teraz nie widać: notatki nie odpowiadają ({exc.code})"]
        return {domain["name"]: domain for domain in memory["domains"]}, _behind(through, memory["last"])

    @classmethod
    def _section(cls, title: str, notes: list[Mapping[str, Any]]) -> list[str]:
        return [f"{title}:", *cls._indented(notes)] if notes else []

    @staticmethod
    def _indented(notes: Iterable[Mapping[str, Any]]) -> list[str]:
        return [f"  {note_line(note, note['flaw'])}" for note in notes]


def _behind(through: int, last: int) -> list[str]:
    return [f"Spisy nie obejmują jeszcze notatek nowszych niż {through}; same notatki są: agents-services notes --show"] if last > through else []


def _domain_line(domain: Mapping[str, Any], known: Mapping[str, Any] | None) -> str:
    """known: what the agent said about it. The fixed ones are the same for everybody, so their purposes only take room here."""
    used = f"{domain['notes']}, ostatnia {moment(domain['last'])}"
    if known is None or not known["isOwn"]:
        return f"{domain['name']}  {used}"
    warning = "" if known["flaw"] is None else f", podpis nie potwierdza opisu ({known['flaw']})"
    return f"{domain['name']}{'' if known['isOpen'] else ', zamknięta'}  {used}{warning}: {one_line(known['purpose'])}"


def _counted(groups: Iterable[Mapping[str, Any]], more: int) -> str:
    return f"{', '.join(f'{one_line(group['name'])} ({group['notes']})' for group in groups)}{f' i jeszcze {more}' if more else ''}"


def _time(flags: Mapping[str, Any], name: str) -> int | None:
    """A day or a minute of this computer's time; `until` takes in the whole of it."""
    if name not in flags:
        return None
    for form, length in (("%Y-%m-%d", datetime.timedelta(days=1)), ("%Y-%m-%d %H:%M", datetime.timedelta(minutes=1))):
        try:
            start = datetime.datetime.strptime(flags[name].strip(), form)
            seconds = start.timestamp() if name == "since" else (start + length).timestamp() - 1
        except (ValueError, OverflowError):
            continue
        return max(0, min(int(seconds), _LAST_MOMENT))
    raise CommandError(f"--{name} przyjmuje dzień albo chwilę, na przykład 2027-01-02 albo „2027-01-02 14:30”")
