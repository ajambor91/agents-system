"""How the fields of a domain are typed and shown: „stan*=szkic|zbadane; wynalazca” describes them, „stan=szkic; wynalazca=Jan Heweliusz” fills them in."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from lib.office.commands import one_line

from .command_error import CommandError


def described(text: str) -> list[dict[str, Any]]:
    """A star: the field cannot be left out. After the sign of equality: the only values allowed."""
    fields = []
    for part in _parts(text):
        name, equals, options = part.partition("=")
        values = [value.strip() for value in options.split("|")] if equals else []
        if not all(values):
            raise CommandError(f"Po znaku = w „{one_line(part)}” podaj wartości do wyboru, na przykład stan=szkic|zbadane")
        label = name.strip()
        fields.append({"name": label.removesuffix("*").strip(), "isRequired": label.endswith("*"), "values": values})
    return fields


def filled_in(text: str) -> list[dict[str, str]]:
    fields = []
    for part in _parts(text):
        name, equals, value = part.partition("=")
        if not equals:
            raise CommandError("--fields przyjmuje pola po średniku, na przykład „stan=szkic; wynalazca=Jan Heweliusz”")
        fields.append({"name": name.strip(), "value": value.strip()})
    return fields


def description_line(fields: Iterable[Mapping[str, Any]]) -> str:
    return "; ".join(f"{field['name']}{'*' if field['isRequired'] else ''}{'=' if field['values'] else ''}{'|'.join(map(one_line, field['values']))}" for field in fields)


def values_line(fields: Iterable[Mapping[str, str]]) -> str:
    return "; ".join(f"{field['name']}={one_line(field['value'])}" for field in fields)


def _parts(text: str) -> list[str]:
    return [part.strip() for part in text.split(";") if part.strip()]
