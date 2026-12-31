"""What a person should read after a command on an agent; machines read the result itself."""
from __future__ import annotations

from typing import Any


class ResultMessage:
    """Texts by the method of the runtime; a turn answers with the words of the agent."""

    DONE = {
        'install_agent': "Agent {name} jest zainstalowany.",
        'remove_agent': "Agent {name} jest usunięty.",
        'run_agent': "{message}",
        'apply_shell': "Powłoka agenta {name} jest ustawiona.",
        'apply_personality': "Osobowość agenta {name} jest ustawiona.",
        'apply_tools': "Narzędzia agenta {name} są ustawione.",
    }
    FAILED = {
        'install_agent': "Instalacja agenta {name} nie powiodła się",
        'remove_agent': "Usunięcie agenta {name} nie powiodło się",
        'run_agent': "Agent {name} nie odpowiedział",
        'apply_shell': "Nie udało się ustawić powłoki agenta {name}",
        'apply_personality': "Nie udało się ustawić osobowości agenta {name}",
        'apply_tools': "Nie udało się ustawić narzędzi agenta {name}",
    }
    # Said after every step that depends on the grant, because such an agent only talks.
    WITHOUT_SHELL = ("Agent {name} nie ma nadanej powłoki, więc nie wykona żadnych poleceń. "
                     "Nadaje ją wpis \"shell_access\": true w jego config.json.")
    CLEANED = {
        'cleaning_cleaned': "Po nieudanej instalacji posprzątano.",
        'cleaning_error': "Sprzątanie po nieudanej instalacji też się nie powiodło; sprawdź, co zostało.",
    }

    @classmethod
    def text(cls, method: str, name: str | None, successful: bool, details: dict[str, Any]) -> str:
        known = {'name': details.get('name') or name or '(nieznany)', 'message': details.get('message') or ''}
        if successful:
            lines = [cls.DONE[method].format(**known)]
            if details.get('moved_aside'):
                lines.append(f"Odłożono na bok: {', '.join(map(str, details['moved_aside']))}")
            if details.get('shell_access') is False:
                lines.append(cls.WITHOUT_SHELL.format(**known))
            return "\n".join(lines)
        reasons = "; ".join(str(reason) for reason in (details.get('exceptions') or {}).values())
        lines = [f"{cls.FAILED[method].format(**known)}: {reasons or 'nieznany powód'}"]
        cleaned = cls.CLEANED.get(details.get('status'))
        return "\n".join(lines + [cleaned] if cleaned else lines)
