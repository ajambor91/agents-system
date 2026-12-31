"""What the commands of both offices have in common: reading flags and naming rights and bans."""
from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any


class OfficeError(ValueError):
    """The office refuses a command; the message is for whoever typed it."""


def text_flag(flags: Mapping[str, Any], name: str) -> str:
    value = flags.get(name)
    if not isinstance(value, str) or not value.strip():
        raise OfficeError(f"Podaj --{name}")
    return value.strip()


def days_flag(flags: Mapping[str, Any]) -> int:
    try:
        return int(flags.get("days"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise OfficeError("Podaj --days, liczbę dni") from None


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


def moment(seconds: int) -> str:
    return datetime.datetime.fromtimestamp(seconds).strftime("%Y-%m-%d %H:%M")
