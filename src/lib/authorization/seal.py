"""Seal a document and open a sealed one."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .consts import (ACTIVE, AUTHORIZATION, CLOCK_SKEW_SECONDS, LASTING_TYPES, MAX_AUTHORIZATION_SECONDS,
                     MAX_PAYLOAD_BYTES, MAX_REQUEST_SECONDS, RECORD, REVOKED, ROLE_OF_TYPE, SEAL_DOMAIN)
from .documents import check, parse
from .encoding import from_base64, to_base64
from .exceptions import Refused
from .keys import KeyRegistry, PublicKey, SigningKey


@dataclass(frozen=True, slots=True)
class Opened:
    """A document whose seal holds, and the key that sealed it."""

    document: dict[str, Any]
    key: PublicKey


def seal(document_type: str, document: dict[str, Any], key: SigningKey) -> dict[str, str]:
    """The document is checked first, so a signer never seals what nobody would accept."""
    check(document_type, document)
    payload = json.dumps(document, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise Refused("MALFORMED_PAYLOAD", "The document is too large")
    return seal_bytes(document_type, payload, key)


def seal_bytes(document_type: str, payload: bytes, key: SigningKey) -> dict[str, str]:
    return {"kid": key.kid, "payload": to_base64(payload), "signature": to_base64(key.sign(_message(document_type, payload)))}


def open_seal(document_type: str, sealed: Any, keys: KeyRegistry, now: int) -> Opened:
    """The document, or Refused. The checks go in the contract's order (chapter 8)."""
    if (not isinstance(sealed, dict) or set(sealed) != {"kid", "payload", "signature"}
            or not isinstance(sealed["kid"], str)):
        raise Refused("MALFORMED_SEAL")
    payload, signature = from_base64(sealed["payload"]), from_base64(sealed["signature"])
    if payload is None or signature is None or len(signature) != 64 or len(payload) > MAX_PAYLOAD_BYTES:
        raise Refused("MALFORMED_SEAL")

    key = keys.get(sealed["kid"])
    if key is None:
        raise Refused("UNKNOWN_KEY")
    if key.state == REVOKED:
        raise Refused("KEY_REVOKED")
    if key.state != ACTIVE and document_type not in LASTING_TYPES:
        raise Refused("KEY_RETIRING")
    if key.role != ROLE_OF_TYPE[document_type]:
        raise Refused("WRONG_ROLE")
    if not key.verifies(signature, _message(document_type, payload)):
        raise Refused("BAD_SIGNATURE")

    document = parse(document_type, payload)
    _check_owner(document_type, document, key)
    _check_time(document_type, document, now)
    return Opened(document=document, key=key)


def _message(document_type: str, payload: bytes) -> bytes:
    return SEAL_DOMAIN.format(type=document_type).encode("ascii") + payload


def _check_owner(document_type: str, document: dict[str, Any], key: PublicKey) -> None:
    if key.role == "agent" and document["subject"] != key.owner:
        raise Refused("WRONG_SUBJECT")
    if document_type == AUTHORIZATION and document["resource"].split("/")[0] != key.owner:
        raise Refused("WRONG_OFFICE")


def _check_time(document_type: str, document: dict[str, Any], now: int) -> None:
    issued = document["createdAt"] if document_type == RECORD else document["iat"]
    if issued > now + CLOCK_SKEW_SECONDS:
        raise Refused("NOT_YET_VALID")
    if document_type == RECORD:
        return
    if now >= document["exp"]:
        raise Refused("EXPIRED")
    longest = MAX_AUTHORIZATION_SECONDS if document_type == AUTHORIZATION else MAX_REQUEST_SECONDS
    if document["exp"] - document["iat"] > longest:
        raise Refused("LIFETIME_TOO_LONG")
