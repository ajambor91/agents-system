"""Shape of the four sealed documents. An unknown or missing field makes a document invalid."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from .consts import (ACTIONS, ATTESTATION, AUTHORIZATION, IDENTIFIER, KID, MAX_SAFE_INTEGER, RECORD, REQUEST, SCOPES,
                     SEGMENT, SHA256, SUBJECT)
from .exceptions import Refused
from .resources import is_resource

Check = Callable[[Any], bool]


def _matches(pattern: Any) -> Check:
    return lambda value: isinstance(value, str) and pattern.fullmatch(value) is not None


def _one_of(*values: str) -> Check:
    return lambda value: isinstance(value, str) and value in values


def _or_null(check: Check) -> Check:
    return lambda value: value is None or check(value)


def _integer(minimum: int) -> Check:
    return lambda value: type(value) is int and minimum <= value <= MAX_SAFE_INTEGER


def _list_of(check: Check, *, minimum: int) -> Check:
    return lambda value: (isinstance(value, list) and minimum <= len(value) <= 64
                          and all(check(item) for item in value) and len(set(value)) == len(value))


_subject, _segment, _identifier, _sha256 = _matches(SUBJECT), _matches(SEGMENT), _matches(IDENTIFIER), _matches(SHA256)
_action, _time = _one_of(*ACTIONS), _integer(0)

FIELDS: dict[str, dict[str, Check]] = {
    REQUEST: {
        "subject": _subject, "aud": _segment, "action": _action, "resource": is_resource, "bodySha256": _sha256,
        "operationId": _identifier, "sessionId": _or_null(_identifier), "iat": _time, "exp": _time,
    },
    RECORD: {
        "subject": _subject, "resource": is_resource, "recordId": _identifier, "kind": _segment,
        "seq": _integer(1), "createdAt": _time, "bodySha256": _sha256,
    },
    ATTESTATION: {
        "subject": _subject, "uid": _integer(0), "aud": _segment, "action": _action, "resource": is_resource,
        "bodySha256": _sha256, "operationId": _identifier, "iat": _time, "exp": _time,
    },
    AUTHORIZATION: {
        "grantId": _identifier, "subject": _subject, "subjectKid": _or_null(_matches(KID)),
        "actions": _list_of(_action, minimum=1), "resource": is_resource, "scope": _one_of(*SCOPES),
        "origin": _one_of("granted", "requested"), "approvedBy": _one_of("human", "automat", "nobody"),
        "requestId": _or_null(_identifier), "overrides": _list_of(_identifier, minimum=0),
        "bodySha256": _or_null(_sha256), "maxUses": _or_null(_integer(1)), "iat": _time, "exp": _time,
    },
}


def parse(document_type: str, payload: bytes) -> dict[str, Any]:
    """The document, or Refused MALFORMED_PAYLOAD.

    Only one spelling is accepted, the one written by to_payload(). Any other, such as a field given twice,
    could mean something else to another parser, although the seal holds.
    """
    try:
        document = json.loads(payload.decode("utf-8"), parse_constant=_no_constant)
    except (ValueError, RecursionError) as exc:
        raise Refused("MALFORMED_PAYLOAD", "The document is not a JSON object in UTF-8") from exc
    check(document_type, document)
    if to_payload(document) != payload:
        raise Refused("MALFORMED_PAYLOAD", "The document is not in its only accepted spelling")
    return document


def to_payload(document: dict[str, Any]) -> bytes:
    """The same bytes as JSON.stringify in shared-auth."""
    return json.dumps(document, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def check(document_type: str, document: Any) -> None:
    fields = FIELDS[document_type]
    if not isinstance(document, dict) or set(document) != set(fields):
        raise Refused("MALFORMED_PAYLOAD", f"Wrong set of fields in {document_type}")
    for name, is_valid in fields.items():
        if not is_valid(document[name]):
            raise Refused("MALFORMED_PAYLOAD", f"Wrong value of {document_type}.{name}")
    if "exp" in document and document["exp"] <= document["iat"]:
        raise Refused("MALFORMED_PAYLOAD", f"{document_type}: exp must be later than iat")
    if document_type == AUTHORIZATION:
        _check_authorization(document)


def _check_authorization(document: dict[str, Any]) -> None:
    if document["origin"] == "granted" and (document["approvedBy"] != "human" or document["requestId"] is not None):
        raise Refused("MALFORMED_PAYLOAD", "A right granted from above comes from a human and has no request")
    if document["origin"] == "requested" and document["requestId"] is None:
        raise Refused("MALFORMED_PAYLOAD", "A requested right names its request")
    if document["overrides"] and document["approvedBy"] != "human":
        raise Refused("MALFORMED_PAYLOAD", "Only a human lifts a ban")


def _no_constant(name: str) -> None:
    raise ValueError(f"{name} is not JSON")
