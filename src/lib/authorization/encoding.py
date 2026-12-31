"""Base64 in its only correct spelling, and SHA-256."""

from __future__ import annotations

import base64
import binascii
import hashlib
from typing import Any


def to_base64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def from_base64(text: Any) -> bytes | None:
    """None for anything that to_base64 would not have written."""
    if not isinstance(text, str):
        return None
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        return None
    return data if to_base64(data) == text else None


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
