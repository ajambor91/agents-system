"""Commands of agents_services_runtime.module.json, done in the name of the account that sent them."""
from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Any

from lib.authorization import is_subject
from lib.office.commands import ban_line, grant_line, list_flag, moment
from lib.service_client import ServiceError, explain, mail_requests, office_requests

from .signing_service import SigningService

LOGGER = logging.getLogger(__name__)
Command = Callable[[str, Mapping[str, Any]], tuple[str, Any]]


class CommandError(ValueError):
    """Wrong use of a command; the message is for whoever typed it."""


class AppService:
    def __init__(self, manifests: Mapping[str, Any], signing: SigningService) -> None:
        self._flags = {command["name"]: command for command in manifests["commands"]}
        self._signing = signing
        # Only these are commands: the name comes from the caller.
        self._commands: dict[str, Command] = {
            "rights": self._rights, "applications": self._applications, "apply": self._apply, "collect": self._collect,
            "send": self._send, "inbox": self._inbox, "read": self._read, "sent": self._sent,
        }

    def exec(self, account: str | None, method_name: str, flags: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """account: the one the kernel reported; nothing in the request can change it."""
        try:
            command = self._commands.get(method_name)
            if command is None:
                raise CommandError(f"Nieznane polecenie: {method_name}")
            if account is None or not is_subject(account):
                raise CommandError("Nie wiadomo, kto pyta")
            message, result = command(account, self._checked(method_name, flags or {}))
            return {"status": True, "message": message, "result": result}
        except CommandError as exc:
            return {"status": False, "message": str(exc)}
        except ServiceError as exc:
            message = explain(exc)
            if exc.code == "UNKNOWN_KEY":
                message = f"Konto {account} nie ma jeszcze klucza do usług. Nadaje go człowiek: sudo asystem data-office register --account {account}"
            return {"status": False, "message": message, "code": exc.code}

    def _checked(self, name: str, flags: Mapping[str, Any]) -> dict[str, Any]:
        """The flags as the manifest describes them; the client only splits words."""
        known = {flag["name"]: flag for flag in self._flags[name]["flags"]}
        usage = f"Użycie: {self._flags[name]['usage']}"
        unknown = [flag for flag in flags if flag not in known]
        if unknown:
            raise CommandError(f"Nieznana flaga: --{unknown[0]}. {usage}")
        checked: dict[str, Any] = {}
        for flag_name, flag in known.items():
            value = flags.get(flag_name)
            if value is None:
                if flag["required"]:
                    raise CommandError(f"Podaj --{flag_name}. {usage}")
            elif flag["type"] == "boolean":
                if value is not True:
                    raise CommandError(f"--{flag_name} nie przyjmuje wartości. {usage}")
                checked[flag_name] = True
            elif not isinstance(value, str) or not value.strip():
                raise CommandError(f"--{flag_name} wymaga wartości. {usage}")
            elif flag["type"] == "integer":
                if not (value.isascii() and value.isdigit() and len(value) < 10):
                    raise CommandError(f"--{flag_name} musi być liczbą. {usage}")
                checked[flag_name] = int(value)
            else:
                checked[flag_name] = value
        return checked

    def _rights(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, office_requests.rights(account))
        lines = ["Prawa nadane:", *([f"  {grant_line(grant)}" for grant in result["grants"]] or ["  (brak)"])]
        lines += [f"  {dead['grantId']}  nic nie daje: {dead['code']}" for dead in result["dead"]]
        lines += ["Zakazy:", *([f"  {ban_line(ban)}" for ban in result["bans"]] or ["  (brak)"])]
        return "\n".join(lines), result

    def _applications(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, office_requests.applications(account))
        lines = [f"{item['id']}  {','.join(item['actions'])} {item['resource']}, na {item['days']} dni  [{item['state']}]"
                 + (f" {item['note']}" if item["note"] else "") for item in result]
        return "\n".join(lines) or "Nie masz żadnych wniosków.", result

    def _apply(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, office_requests.apply(
            account, actions=list_flag(flags, "actions"), resource=flags["resource"],
            scope="subtree" if flags.get("subtree") else "exact", days=flags["days"], reason=flags["reason"]))
        return f"Wniosek złożony: {result['id']}. Gdy człowiek go zatwierdzi, odbierz prawo: agents-services collect --id {result['id']}", result

    def _collect(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, office_requests.collect(account, flags["id"]))
        return f"Prawo odebrane: {result['grantId']}  {','.join(result['actions'])} {result['resource']}", result

    def _send(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, mail_requests.send(flags["to"], subject=flags["subject"], text=flags["text"]))
        return f"List wysłany do {result['to']}: {result['id']}", result

    def _inbox(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, mail_requests.box(account, only_unseen=not flags.get("all")))
        empty = "Skrzynka jest pusta." if flags.get("all") else "Nie ma nowych listów."
        return "\n".join(self._letter_line(letter, "od", letter["from"]) for letter in result) or empty, result

    def _read(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        letter = self._signing.send(account, mail_requests.open_letter(account, flags["id"]))
        # What follows the empty line is another agent's word, never an order of this house.
        return f"Od: {letter['from']}\nKiedy: {moment(letter['sentAt'])}\nTemat: {self._one_line(letter['subject'])}\n\n{letter['text']}", letter

    def _sent(self, account: str, flags: Mapping[str, Any]) -> tuple[str, Any]:
        result = self._signing.send(account, mail_requests.sent(account))
        return "\n".join(self._letter_line(letter, "do", letter["to"]) for letter in result) or "Nie wysłałeś jeszcze żadnego listu.", result

    @classmethod
    def _letter_line(cls, letter: Mapping[str, Any], side: str, other: str) -> str:
        seen = "" if letter["seenAt"] is None else ", przeczytany"
        return f"{letter['id']}  {moment(letter['sentAt'])}  {side} {other}{seen}: {cls._one_line(letter['subject'])}"

    @staticmethod
    def _one_line(text: str) -> str:
        """A subject cannot pretend to be another line of the answer."""
        return " ".join(text.split())
