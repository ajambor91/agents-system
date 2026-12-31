from __future__ import annotations

from .errors import ServiceError

_REFUSALS = {
    "NO_RIGHT": "Brak prawa",
    "BANNED": "Stoi tu zakaz",
    "HARD_BARRIER": "Zabrania tego twarda bariera",
    "MALFORMED_PAYLOAD": "Niedozwolona nazwa konta albo zasobu",
    "UNKNOWN_KEY": "Usługa nie zna tego klucza",
    "KEY_REVOKED": "Ten klucz jest unieważniony",
    "KEY_RETIRING": "Ten klucz został właśnie wymieniony, spróbuj jeszcze raz",
    "REPLAYED": "To żądanie już raz przyszło, albo usługa dopiero wstała; spróbuj jeszcze raz",
    "SERVICE_UNAVAILABLE": "Usługa nie odpowiada",
    "OFFICE_UNAVAILABLE": "Usługa nie może odczytać plików urzędu",
    "UNKNOWN_OUTCOME": "Połączenie urwało się w trakcie; zanim powtórzysz, sprawdź, czy rzecz się nie stała",
    "INTERNAL": "Błąd po stronie usługi, szczegóły są w jej logu",
}


def explain(error: ServiceError) -> str:
    """The refusal in Polish, for whoever typed the command."""
    refusal = _REFUSALS.get(error.code)
    if refusal is None:
        return f"{error} ({error.code})"
    # Only these three say more than their code: the reason of a ban, or what was asked.
    return f"{refusal} ({error.code}): {error}" if error.code in ("NO_RIGHT", "BANNED", "HARD_BARRIER") else f"{refusal} ({error.code})."
