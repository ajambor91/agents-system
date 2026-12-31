"""Resource paths: ipc/agents_manager_runtime/run_agent/mimir."""

from __future__ import annotations

from typing import Any

from .consts import EXACT, MAX_RESOURCE_CHARACTERS, MAX_RESOURCE_SEGMENTS, OFFICES, SEGMENT, SUBJECT


def is_resource(value: Any) -> bool:
    if not isinstance(value, str) or len(value) > MAX_RESOURCE_CHARACTERS:
        return False
    segments = value.split("/")
    return (len(segments) <= MAX_RESOURCE_SEGMENTS and segments[0] in OFFICES
            and all(SEGMENT.fullmatch(segment) for segment in segments))


def is_subject(value: Any) -> bool:
    """An account name; safe as one part of a path."""
    return isinstance(value, str) and SUBJECT.fullmatch(value) is not None


def is_within(resource: str, branch: str) -> bool:
    """The branch itself or anything under it; "room/sejmik" is not within "room/sejm"."""
    return resource == branch or resource.startswith(branch + "/")


def covers(scope: str, granted: str, resource: str) -> bool:
    return resource == granted if scope == EXACT else is_within(resource, granted)
