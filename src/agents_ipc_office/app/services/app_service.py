"""Commands of agents_ipc_office.module.json: check the flags, run the use case, say what happened."""
from __future__ import annotations

import logging
from typing import Any

from lib.authorization import ConfigurationInvalid, Refused
from lib.office.commands import OfficeError, ban_line, days_flag, grant_line, list_flag, still_banned_line, text_flag

from .office_service import OfficeService

LOGGER = logging.getLogger(__name__)


class AppService:
    # Only these methods are commands: the name comes from the caller.
    COMMANDS = ("init", "grant", "revoke", "ban", "unban", "list", "check", "rotate_keys")

    def __init__(self, office: OfficeService, runtime_account: str) -> None:
        self._office = office
        self._runtime_account = runtime_account

    def exec(self, method_name: str, flags: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            if method_name not in self.COMMANDS:
                raise OfficeError(f"Nieznane polecenie urzędu: {method_name}")
            message, result = getattr(self, f"_{method_name}")(flags or {})
            return {"status": True, "message": message, "result": result}
        except (OfficeError, ConfigurationInvalid, Refused) as exc:
            return {"status": False, "message": str(exc)}
        except FileNotFoundError as exc:
            return {"status": False, "message": f"Urząd nie jest założony, brakuje {exc.filename}. Załóż go: sudo asystem office init --run"}
        except OSError as exc:
            LOGGER.exception("Office command failed: command=%s", method_name)
            return {"status": False, "message": f"Nie udało się: {exc}"}

    def _init(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._office.init(self._runtime_account)
        return ("Urząd założony." if result["created"] else "Urząd już jest, niczego nie zmieniam."), result

    def _grant(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._office.grant(text_flag(flags, "account"), text_flag(flags, "resource"), days_flag(flags),
                                    subtree=bool(flags.get("subtree")), lifts=list_flag(flags, "lifts"))
        lines = [f"Nadane: {grant_line(result['grant'])}"]
        for ban in result["still_banned"]:
            lines.append(still_banned_line(ban))
        return "\n".join(lines), result

    def _revoke(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._office.revoke(text_flag(flags, "id"))
        return f"Cofnięte: {result['grant_id']} ({result['account']})", result

    def _ban(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._office.ban(text_flag(flags, "account"), text_flag(flags, "resource"), text_flag(flags, "reason"))
        return f"Zakaz: {ban_line(result['ban'])}", result

    def _unban(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._office.unban(text_flag(flags, "id"))
        return f"Zakaz zdjęty: {result['ban_id']}", result

    def _list(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._office.list()
        lines = [f"Twarda bariera: {'włączona' if result['hard_barrier'] else 'wyłączona'}", "Prawa nadane:"]
        lines += [f"  {grant_line(grant)}" for grant in result["grants"]] or ["  (brak)"]
        lines += [f"  {dead['grant_id']}  {dead['account']}  nic nie daje: {dead['code']}" for dead in result["dead_grants"]]
        lines += ["Zakazy:", *([f"  {ban_line(ban)}" for ban in result["bans"]] or ["  (brak)"])]
        return "\n".join(lines), result

    def _check(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._office.check(text_flag(flags, "account"), text_flag(flags, "resource"))
        if not result["allowed"]:
            return f"Nie wolno ({result['code']}): {result['reason']}", result
        return ("Wolno, na mocy " + (f"prawa {result['grant_id']}" if result["grant_id"] else "praw podstawowych")), result

    def _rotate_keys(self, flags: dict[str, Any]) -> tuple[str, Any]:
        result = self._office.rotate_keys(self._runtime_account, stolen=bool(flags.get("stolen")))
        return ("Klucze wymienione, stare i wszystkie nadane nimi prawa są nieważne." if result["stolen"]
                else "Klucze wymienione. Prawa nadane wcześniej działają do swojego terminu."), result
