"""How notes are shown, wherever they come from."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from lib.office.commands import moment, one_line

SAYS = {"corrects": "Prostuje", "replaces": "Zastępuje", "disputes": "Podważa", "closes": "Zamyka"}
HEARS = {"corrects": "sprostowana przez", "replaces": "zastąpiona przez", "disputes": "podważona przez", "closes": "zamknięta przez"}


def note_line(note: Mapping[str, Any], flaw: str | None = None) -> str:
    """flaw: why its signature is not to be trusted."""
    later = "".join(f", {HEARS[one['relation']]} {one['by']}" for one in note["later"])
    warning = "" if flaw is None else f", podpis jej nie potwierdza ({flaw})"
    return f"{note['id']}  {moment(note['at'])}  {note['domain']}{later}{warning}: {one_line(note['title'])}"
