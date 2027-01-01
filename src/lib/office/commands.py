"""What the commands of both offices have in common: reading flags, naming rights and bans, showing the words of others."""
from __future__ import annotations

import datetime
import re
from collections.abc import Mapping
from typing import Any

# Characters that move the cursor or turn the direction of writing. They are shown by their numbers: with them
# a text from somebody else could cover a line of the house with one of its own.
_STEERING = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]")


class OfficeError(ValueError):
    """The office refuses a command; the message is for whoever typed it."""


def text_flag(flags: Mapping[str, Any], name: str) -> str:
    value = flags.get(name)
    if not isinstance(value, str) or not value.strip():
        raise OfficeError(f"Podaj --{name}")
    return value.strip()


def days_flag(flags: Mapping[str, Any]) -> int:
    return number_flag(flags, "days", "liczbę dni")


def number_flag(flags: Mapping[str, Any], name: str, meaning: str) -> int:
    try:
        return int(flags.get(name))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise OfficeError(f"Podaj --{name}, {meaning}") from None


def list_flag(flags: Mapping[str, Any], name: str) -> list[str]:
    """Values separated by commas; none when the flag is missing."""
    return [item.strip() for item in str(flags.get(name) or "").split(",") if item.strip()]


def grant_line(grant: Mapping[str, Any]) -> str:
    actions = "" if grant["actions"] == ["call"] else f"{','.join(grant['actions'])} "
    branch = " i wszystko pod nim" if grant["scope"] == "subtree" else ""
    lifts = f", łamie zakazy: {', '.join(grant['overrides'])}" if grant["overrides"] else ""
    return f"{grant['grantId']}  {grant['subject']}  {actions}{grant['resource']}{branch}, do {moment(grant['exp'])}{lifts}"


def ban_line(ban: Mapping[str, Any]) -> str:
    # IPC bans always concern calls; there the actions would only be noise.
    actions = "" if set(ban["actions"]) == {"call"} else f"{','.join(sorted(ban['actions']))} "
    return f"{ban['banId']}  {ban['subject']}  {actions}{ban['resource']}: {ban['reason']}"


def still_banned_line(ban: Mapping[str, Any]) -> str:
    return (f"Uwaga, zakaz {ban['banId']} dalej tu stoi ({ban['resource']}: {ban['reason']}). "
            f"Aby to prawo go łamało, nadaj je z --lifts {ban['banId']}.")


def room_line(room: Mapping[str, Any], news: str = "") -> str:
    """news: what else to say about it, before its purpose."""
    closed = ", zamknięta" if room["state"] == "closed" else ""
    return f"{room['place']}  {room['retentionHours']} h{closed}{news}: {one_line(room['purpose'])}"


def announcement_line(announcement: Mapping[str, Any], news: str = "") -> str:
    """news: what else to say about it, before its title."""
    withdrawn = "" if announcement["withdrawnAt"] is None else ", wycofane"
    return f"{announcement['id']}  {moment(announcement['at'])}  {announcement['author']}{withdrawn}{news}: {one_line(announcement['title'])}"


def moment(seconds: int) -> str:
    return datetime.datetime.fromtimestamp(seconds).strftime("%Y-%m-%d %H:%M")


def one_line(text: str) -> str:
    """Somebody else's words inside a line of ours: they can be neither another line nor an order to the terminal."""
    return _visible(" ".join(text.split()))


def quoted(text: str) -> str:
    """Somebody else's text under our lines, every line of it marked."""
    return "\n".join(f"| {_visible(line)}" for line in text.splitlines())


def _visible(text: str) -> str:
    return _STEERING.sub(lambda found: f"<U+{ord(found[0]):04X}>", text)
