"""What a person should read about an agent's login; machines read the result itself."""
from __future__ import annotations

from datetime import datetime
from typing import Any


class LoginMessage:
    @classmethod
    def text(cls, name: str, details: dict[str, Any]) -> str:
        status = details.get('status')
        lines = {
            'login_completed': [f"Agent {name} jest zalogowany do dostawcy {details.get('provider')}."],
            'login_cancelled': [f"Przerwano logowanie agenta {name}."],
            'login_not_pending': [f"Żadne logowanie agenta {name} nie czeka na kod."],
            'login_checked': [],
        }.get(status)
        if status == 'login_waiting':
            lines = cls._code(name, details)
        if lines is None:
            return f"Logowanie agenta {name} nie powiodło się: {cls._reasons(details)}"
        if details.get('model') is not None:
            lines += cls._logins(details)
        if details.get('exceptions'):
            lines.append(f"Ostatnie logowanie nie powiodło się: {cls._reasons(details)}")
        return "\n".join(lines)

    @classmethod
    def _code(cls, name: str, details: dict[str, Any]) -> list[str]:
        return [
            f"Agent {name} czeka na potwierdzenie logowania u dostawcy {details.get('provider')}.",
            f"  1. Otwórz:    {details.get('verification_url')}",
            f"  2. Wpisz kod: {details.get('user_code')}   (ważny do {cls._time(details.get('expires_at'))})",
            f"Wynik: asystem agents login-status -n {name}. Przerwanie: asystem agents login -n {name} --cancel.",
        ]

    @classmethod
    def _logins(cls, details: dict[str, Any]) -> list[str]:
        ready = "gotowe do użycia" if details.get('ready') else "brak logowania, którego można teraz użyć"
        lines = [f"Model: {details['model'] or 'nieustawiony'}. Logowanie: {ready}."]
        for profile in details.get('profiles') or []:
            notes = [str(profile.get('status'))]
            if profile.get('expires_at'):
                notes.append(f"ważne do {cls._time(profile['expires_at'])}")
            if profile.get('paused_until'):
                notes.append(f"wstrzymane do {cls._time(profile['paused_until'])}")
            lines.append(f"  - {profile.get('id')}: {', '.join(notes)}")
        return lines

    @staticmethod
    def _reasons(details: dict[str, Any]) -> str:
        return "; ".join(str(reason) for reason in (details.get('exceptions') or {}).values()) or "nieznany powód"

    @staticmethod
    def _time(value: Any) -> str:
        try:
            moment = datetime.fromisoformat(value)
        except (TypeError, ValueError):
            return str(value)
        today = datetime.now(moment.tzinfo).date() == moment.date()
        return moment.strftime("%H:%M" if today else "%Y-%m-%d %H:%M")
