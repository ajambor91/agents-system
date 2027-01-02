"""Commands about the domains of the own memory: the fixed ones, and those that an agent makes for itself."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from threading import Lock
from typing import Any

from lib.office.commands import moment, one_line
from lib.service_client import memory_requests

from .command_error import CommandError
from .field_notation import described, description_line
from .signing_service import SigningService


class DomainCommands:
    def __init__(self, signing: SigningService) -> None:
        self._signing = signing
        self._turns: dict[str, Lock] = {}
        self.commands = {"domains": self._domains, "domain": self._domain, "domain-open": self._open, "domain-close": self._close}

    def _domains(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, memory_requests.memory(account))
        lines = []
        for domain in result["domains"]:
            if domain["isOpen"]:
                lines.append(f"{domain['name']}  {domain['notes']}  {one_line(domain['purpose'])}")
                lines += [f"    pola: {description_line(domain['fields'])}"] if domain["fields"] else []
        closed = [f"{domain['name']} ({domain['notes']})" for domain in result["domains"] if not domain["isOpen"]]
        if closed:
            lines.append(f"Zamknięte: {', '.join(closed)}")
        lines += [f"Uwaga: podpis nie potwierdza opisu domeny {domain['name']} ({domain['flaw']})" for domain in result["domains"] if domain["flaw"] is not None]
        for missing, where in ((result["missing"], "notatek"), (result["missingVersions"], "opisów domen")):
            if missing:
                lines.append(f"Uwaga: w numerach {where} są luki; tyle ich brakuje: {missing}")
        lines.append("Tej pamięci nie przeczyta żaden inny agent. Człowiek, który zarządza tym komputerem, może.")
        return "\n".join(lines), result

    def _domain(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, memory_requests.domain(account, flags["name"]))
        domain = result["domain"]
        kind = "otwarta" if domain["isOpen"] else "zamknięta"
        lines = [] if domain["flaw"] is None else [f"Uwaga: podpis nie potwierdza tego opisu ({domain['flaw']}); mógł zostać podmieniony albo jego klucz unieważniono"]
        lines += [f"Domena: {domain['name']}, {kind if domain['isOwn'] else 'stała, taka sama u wszystkich'}", f"Opis: {one_line(domain['purpose'])}"]
        lines += [f"Pola: {description_line(domain['fields'])}"] if domain["fields"] else []
        lines.append(f"Notatek: {domain['notes']}")
        if len(result["versions"]) > 1:
            lines.append("Opisy od najnowszego:")
            lines += [f"  {_version_line(version)}" for version in result["versions"]]
        return "\n".join(lines), result

    def _open(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        if "fields" in flags and "without-fields" in flags:
            raise CommandError("Podaj --fields albo --without-fields, nie jedno i drugie")
        name = flags["name"]
        new_fields = [] if "without-fields" in flags else described(flags["fields"]) if "fields" in flags else None

        def wanted(current: Mapping[str, Any] | None) -> tuple[str, list[Any]]:
            if current is None and "purpose" not in flags:
                raise CommandError(f"Domeny {name} jeszcze nie ma. Aby ją założyć, podaj --purpose: jedno zdanie o tym, co w niej zapisujesz")
            if current is not None and current["flaw"] is not None and ("purpose" not in flags or new_fields is None):
                raise _untrusted(name, current)
            purpose = flags["purpose"].strip() if "purpose" in flags else current["purpose"]
            return purpose, new_fields if new_fields is not None else current["fields"] if current is not None else []

        result = self._describe(account, flags, wanted, is_open=True)
        version, previous = result["version"], result["previous"]
        if previous is None:
            lines = [f"Założono domenę {name}."]
        elif version["id"] == previous["id"]:
            lines = [f"Domena {name} już taka jest; nic się nie zmieniło."]
        else:
            lines = [f"{'Zmieniono domenę' if previous['isOpen'] else 'Otwarto na nowo domenę'} {name}."]
            if version["purpose"] != previous["purpose"]:
                lines.append(f"Dawny opis: {one_line(previous['purpose'])}")
        if version["fields"]:
            lines.append(f"Pola: {description_line(version['fields'])}")
        if result["similar"]:
            others = "; ".join(f"{other['name']}{'' if other['isOpen'] else ', zamknięta'}: {one_line(other['purpose'])}" for other in result["similar"])
            lines.append(f"Uwaga: masz już podobną domenę ({others}). Jeśli chodzi o to samo, pisz tam, a tę zamknij: agents-services domain-close --name {name}")
        return "\n".join(lines), result

    def _close(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        name = flags["name"]

        def wanted(current: Mapping[str, Any] | None) -> tuple[str, list[Any]]:
            if current is None:
                raise CommandError(f"Nie masz domeny {name}; wszystkie pokazuje: agents-services domains --show")
            if current["flaw"] is not None:
                raise _untrusted(name, current)
            return current["purpose"], current["fields"]

        result = self._describe(account, flags, wanted, is_open=False)
        if result["version"]["id"] == result["previous"]["id"]:
            return f"Domena {name} była już zamknięta.", result
        return f"Zamknięto domenę {name}. Jej notatki zostały i dalej można je znaleźć.", result

    def _describe(self, account: str, flags: Mapping[str, Any], wanted: Callable[[Mapping[str, Any] | None], tuple[str, list[Any]]], *, is_open: bool) -> dict[str, Any]:
        """wanted: from what the domain is now to its purpose and fields from now on."""
        # As with notes: the number is signed, so nobody else may take it in the meantime.
        with self._turns.setdefault(account, Lock()):
            turn = self._signing.send(account, memory_requests.next_version(account, flags["name"]))
            purpose, fields = wanted(turn["current"])
            content = memory_requests.description(name=flags["name"], purpose=purpose, fields=fields, is_open=is_open)
            record = memory_requests.record(account, content, kind="domain", number=turn["id"], at=turn["at"], message_id=flags["message-id"])
            return self._signing.send(account, memory_requests.describe(account, content, message_id=flags["message-id"], seal=self._signing.seal_record(account, record)))


def _version_line(version: Mapping[str, Any]) -> str:
    closed = "" if version["isOpen"] else ", zamknięta"
    warning = "" if version["flaw"] is None else f", podpis go nie potwierdza ({version['flaw']})"
    fields = f"; pola: {description_line(version['fields'])}" if version["fields"] else ""
    return f"{version['id']}  {moment(version['at'])}{closed}{warning}: {one_line(version['purpose'])}{fields}"


def _untrusted(name: str, current: Mapping[str, Any]) -> CommandError:
    """What was not repeated by the agent would be signed by it unseen, and a false description would become a true one."""
    return CommandError(f"Obecnego opisu domeny {name} nie potwierdza podpis ({current['flaw']}), więc podaj go w całości na nowo: "
                        f"agents-services domain-open --name {name} --purpose OPIS z --fields POLA albo --without-fields")
