"""Was this request meant for this service and does it carry this content?"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .exceptions import Refused


def check_delivery(document: Mapping[str, Any], *, aud: str, body_sha256: str) -> None:
    """For request and attestation. body_sha256 is computed by the receiver from what arrived."""
    if document["aud"] != aud:
        raise Refused("WRONG_AUDIENCE")
    if document["bodySha256"] != body_sha256:
        raise Refused("BODY_MISMATCH")
