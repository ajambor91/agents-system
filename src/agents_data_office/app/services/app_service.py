"""Commands of agents_data_office.module.json: check the flags, run the use case, say what happened."""
from __future__ import annotations

import logging
import secrets
from typing import Any

from lib.authorization import ConfigurationInvalid, Refused
from lib.office.commands import (
    OfficeError, announcement_line, ban_line, days_flag, grant_line, list_flag, moment, number_flag, one_line, room_line, still_banned_line, text_flag,
)
from lib.service_client import ServiceError, explain

from .announcements_service import AnnouncementsService
from .keys_service import KeysService
from .rights_service import RightsService
from .rooms_service import RoomsService

LOGGER = logging.getLogger(__name__)
STATES = {"OPEN": "czeka na decyzję", "APPROVED": "zatwierdzony, czeka na odbiór", "REJECTED": "odrzucony", "COLLECTED": "odebrany", "EXPIRED": "przeterminowany"}


class AppService:
    # Only these methods are commands: the name comes from the caller.
    COMMANDS = ("init", "register", "unregister", "rotate_keys", "applications", "approve", "reject", "grant", "revoke", "ban", "unban", "list", "check",
                "rooms", "room_open", "room_close", "announcements", "announce", "announcement_withdraw")

    def __init__(self, keys: KeysService, rights: RightsService, catalogue: RoomsService, board: AnnouncementsService) -> None:
        self._keys = keys
        self._rights = rights
        self._catalogue = catalogue
        self._board = board

    def exec(self, method_name: str, flags: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            if method_name not in self.COMMANDS:
                raise OfficeError(f"Nieznane polecenie urzędu: {method_name}")
            message, result = getattr(self, f"_{method_name}")(flags or {})
            return {"status": True, "message": message, "result": result}
        except ServiceError as exc:
            return {"status": False, "message": explain(exc), "code": exc.code}
        except (OfficeError, ConfigurationInvalid, Refused) as exc:
            return {"status": False, "message": str(exc)}
        except FileNotFoundError as exc:
            return {"status": False, "message": f"Urząd nie jest założony, brakuje {exc.filename}. Załóż go: sudo asystem data-office init --run"}
        except OSError as exc:
            LOGGER.exception("Data office command failed: command=%s", method_name)
            return {"status": False, "message": f"Nie udało się: {exc}"}

    def _init(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._keys.init(add_rights=bool(flags.get("add_rights")))
        lines = []
        if "keys" in result["created"]:
            lines.append("Urząd usług założony.")
        elif result["created"]:
            lines.append(f"Urząd usług już był; dołożone: {', '.join(result['created'])}.")
        elif not result["added_rights"]:
            lines.append("Urząd usług już jest, niczego nie zmieniam.")
        if result["added_rights"]:
            lines += ["Dopisane prawa podstawowe:", *map(self._basic_right_line, result["added_rights"]),
                      "Zadziałają po ponownym uruchomieniu kontenerów: sudo asystem agents_data_backend docker_restart --run"]
        if result["missing_rights"]:
            lines += ["Nowy urząd daje też te prawa podstawowe, a ten nie:", *map(self._basic_right_line, result["missing_rights"]),
                      "Jeśli mają tu być, dopisz je: sudo asystem data-office init --run --add-rights"]
        return "\n".join(lines), result

    @staticmethod
    def _basic_right_line(right: dict[str, Any]) -> str:
        who = "każde konto" if right["subject"] == "*" else right["subject"]
        return f"  {who}  {','.join(right['actions'])} {right['resource']}{' i wszystko pod nim' if right['scope'] == 'subtree' else ''}"

    def _register(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._keys.register(text_flag(flags, "account"))
        return f"{result['account']} ma klucz i może wołać usługi.", result

    def _unregister(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._keys.unregister(text_flag(flags, "account"))
        return f"Klucz konta {result['account']} jest nieważny, a z nim wszystkie jego prawa.", result

    def _rotate_keys(self, flags: dict[str, Any]) -> tuple[str, Any]:
        account = text_flag(flags, "account") if flags.get("account") else None
        result = self._keys.rotate_keys(account, stolen=bool(flags.get("stolen")))
        whose = f"Klucz konta {account}" if account else "Klucz urzędu"
        return f"{whose} wymieniony. " + ("Prawa związane ze starym są nieważne." if result["stolen"]
                                          else "Prawa przejdą na nowy najdalej za pół minuty."), result

    def _applications(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._rights.applications()
        shown = result if flags.get("all") else [item for item in result if item["state"] == "OPEN"]
        return "\n".join(line for item in shown for line in self._application_lines(item)) or "Żaden wniosek nie czeka.", shown

    def _approve(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._rights.approve(text_flag(flags, "id"), list_flag(flags, "lifts"))
        lines = [f"Zatwierdzony: {result['id']}. {result['account']} odbierze prawo sam, do {moment(result['expiresAt'])}."]
        lines += [f"Uwaga, zakaz {ban['banId']} dalej tu stoi ({ban['resource']}: {ban['reason']})."
                  for ban in result["bans"] if ban["banId"] not in result["lifts"]]
        return "\n".join(lines), result

    def _reject(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._rights.reject(text_flag(flags, "id"), text_flag(flags, "reason"))
        return f"Odrzucony: {result['id']} ({result['account']})", result

    def _grant(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._rights.grant(
            text_flag(flags, "account"), actions=self._actions(flags), resource=text_flag(flags, "resource"),
            subtree=bool(flags.get("subtree")), days=days_flag(flags), lifts=list_flag(flags, "lifts"))
        return "\n".join([f"Nadane: {grant_line(result['grant'])}", *map(still_banned_line, result["stillBanned"])]), result

    def _revoke(self, flags: dict[str, Any]) -> tuple[str, Any]:
        grant_id = text_flag(flags, "id")
        account = self._rights.revoke(grant_id)
        return f"Cofnięte: {grant_id} ({account})", {"grant_id": grant_id, "account": account}

    def _ban(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._rights.ban(text_flag(flags, "account"), actions=list_flag(flags, "actions") or ["*"],
                                  resource=text_flag(flags, "resource"), reason=text_flag(flags, "reason"))
        return f"Zakaz: {ban_line(result)}", result

    def _unban(self, flags: dict[str, Any]) -> tuple[str, Any]:
        ban_id = text_flag(flags, "id")
        self._rights.unban(ban_id)
        return f"Zakaz zdjęty: {ban_id}", {"ban_id": ban_id}

    def _list(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._rights.list()
        lines = [f"Twarda bariera: {'włączona' if result['hard_barrier'] else 'wyłączona'}",
                 f"Konta z kluczem: {', '.join(result['accounts'])}", "Prawa nadane:"]
        lines += [f"  {grant_line(grant)}" for grant in result["grants"]] or ["  (brak)"]
        lines += [f"  {dead['grant_id']}  {dead['account']}  nic nie daje: {dead['code']}" for dead in result["dead_grants"]]
        lines += ["Zakazy:", *([f"  {ban_line(ban)}" for ban in result["bans"]] or ["  (brak)"])]
        return "\n".join(lines), result

    def _check(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._rights.check(text_flag(flags, "account"), text_flag(flags, "action"), text_flag(flags, "resource"))
        if not result["allowed"]:
            return f"Nie wolno ({result['code']}): {result['reason']}", result
        return ("Wolno, na mocy " + (f"prawa {result['grant_id']}" if result["grant_id"] else "praw podstawowych")), result

    def _rooms(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._catalogue.list()
        return "\n".join(f"{room_line(room)}  (otwarta przez: {room['openedBy']})" for room in result) or "Nie ma jeszcze żadnej izby.", result

    def _room_open(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._catalogue.open(text_flag(flags, "place"), purpose=text_flag(flags, "purpose"), hours=number_flag(flags, "hours", "ile godzin żyje wpis"))
        return f"Izba otwarta: {room_line(result)}", result

    def _room_close(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._catalogue.close(text_flag(flags, "place"))
        return f"Izba zamknięta dla nowych wpisów: {result['place']}", result

    def _announcements(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._board.list(before=text_flag(flags, "before") if flags.get("before") else None)
        lines = [announcement_line(one) for one in result["items"]]
        if result["next"] is not None:
            lines.append(f"Starsze: sudo asystem data-office announcements --show --before {result['next']}")
        return "\n".join(lines) or "Nie ma żadnych ogłoszeń.", result

    def _announce(self, flags: dict[str, Any]) -> tuple[str, Any]:
        number = text_flag(flags, "message_id") if flags.get("message_id") else secrets.token_hex(8)
        try:
            result = self._board.announce(title=text_flag(flags, "title"), text=text_flag(flags, "text"), message_id=number)
        except ServiceError as exc:
            if exc.code != "UNKNOWN_OUTCOME":
                raise
            raise OfficeError(f"Połączenie urwało się w trakcie (UNKNOWN_OUTCOME). Powtórz to samo polecenie z --message-id {number}: "
                              "jeśli ogłoszenie już wisi, drugie nie powstanie.") from exc
        return f"Ogłoszone: {result['id']}", result

    def _announcement_withdraw(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._board.withdraw(text_flag(flags, "id"))
        return f"Ogłoszenie wycofane: {result['id']}", result

    @staticmethod
    def _actions(flags: dict[str, Any]) -> list[str]:
        actions = list_flag(flags, "actions")
        if not actions:
            raise OfficeError("Podaj --actions, na przykład read,append")
        return actions

    @staticmethod
    def _application_lines(item: dict[str, Any]) -> list[str]:
        branch = " i wszystko pod nim" if item["scope"] == "subtree" else ""
        lines = [f"{item['id']}  {item['account']}  {','.join(item['actions'])} {item['resource']}{branch}, na {item['days']} dni  "
                 f"[{STATES.get(item['state'], item['state'])}]",
                 # The agent's words in quotes: they are a request, not a fact.
                 f"    powód podany przez agenta: „{one_line(item['reason'])}”"]
        lines += [f"    stoi tu zakaz {ban['banId']} ({ban['resource']}: {ban['reason']}); aby go złamać: --lifts {ban['banId']}" for ban in item["bans"]]
        return lines
