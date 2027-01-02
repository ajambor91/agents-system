"""Write resources/vectors.json, the cases both libraries must judge alike.

usage (from src): python3 -m lib.authorization.tests.build_vectors

The private keys here are derived from their names and serve only these cases.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any

from lib.authorization import SigningKey, seal, sha256_hex
from lib.authorization.documents import to_payload
from lib.authorization.seal import seal_bytes

TARGET = Path(__file__).resolve().parents[1] / "resources" / "vectors.json"
NOW = 1_800_000_000


def key(name: str) -> SigningKey:
    return SigningKey.from_seed(hashlib.sha256(f"agents-system test key: {name}".encode()).digest())


MIMIR, HUGIN, MIMIR_OLD, MIMIR_STOLEN = key("mimir"), key("hugin"), key("mimir old"), key("mimir stolen")
IPC, DATA, MAIN, STRANGER = key("ipc office"), key("data office"), key("main runtime"), key("stranger")
KEYS = [
    MIMIR.public("agent", "mimir"), HUGIN.public("agent", "hugin"), MIMIR_OLD.public("agent", "mimir", "retiring"),
    MIMIR_STOLEN.public("agent", "mimir", "revoked"), IPC.public("office", "ipc"), DATA.public("office", "data"),
    MAIN.public("runtime", "main"),
]
BODY = "Mości Panowie".encode()
SHA = sha256_hex(BODY)


def request(**changes: Any) -> dict[str, Any]:
    return {"subject": "mimir", "aud": "forum_ministerium", "action": "append", "resource": "data/room/sejm/thread/42",
            "bodySha256": SHA, "operationId": "op-1", "sessionId": None, "iat": NOW, "exp": NOW + 60, **changes}


def record(**changes: Any) -> dict[str, Any]:
    return {"subject": "mimir", "resource": "data/memory/agent/mimir/notes", "recordId": "r-1", "kind": "note",
            "seq": 1, "createdAt": NOW, "bodySha256": SHA, **changes}


def attestation(**changes: Any) -> dict[str, Any]:
    return {"subject": "mimir", "uid": 1007, "aud": "agents_manager_runtime", "action": "call",
            "resource": "ipc/agents_manager_runtime/run_agent/hugin", "bodySha256": SHA, "operationId": "op-1",
            "iat": NOW, "exp": NOW + 60, **changes}


def authorization(**changes: Any) -> dict[str, Any]:
    return {"grantId": "g-1", "subject": "mimir", "subjectKid": MIMIR.kid, "actions": ["append"],
            "resource": "data/room/sejm", "scope": "subtree", "origin": "granted", "approvedBy": "human",
            "requestId": None, "overrides": [], "bodySha256": None, "maxUses": None, "iat": NOW, "exp": NOW + 3600,
            **changes}


def raw(document_type: str, text: str | bytes, signer: SigningKey = MIMIR) -> dict[str, str]:
    """A seal over bytes that seal() would refuse to write."""
    return seal_bytes(document_type, text.encode() if isinstance(text, str) else text, signer)


def unchecked(document_type: str, document: dict[str, Any], signer: SigningKey = MIMIR) -> dict[str, str]:
    return raw(document_type, to_payload(document), signer)


def seals() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []

    def add(name: str, document_type: str, sealed: Any, expect: str = "OK", now: int = NOW) -> None:
        cases.append({"name": name, "type": document_type, "sealed": sealed, "now": now, "expect": expect})

    good = seal("request", request(), MIMIR)
    add("good request", "request", good)
    add("good record", "record", seal("record", record(), MIMIR))
    add("good attestation", "attestation", seal("attestation", attestation(), MAIN))
    add("good authorization", "authorization", seal("authorization", authorization(), DATA))
    add("good requested authorization", "authorization",
        seal("authorization", authorization(origin="requested", requestId="w-1", approvedBy="automat"), DATA))

    add("envelope is not an object", "request", "seal", "MALFORMED_SEAL")
    add("envelope is null", "request", None, "MALFORMED_SEAL")
    add("envelope is a list", "request", [good], "MALFORMED_SEAL")
    add("envelope with an extra field", "request", {**good, "alg": "none"}, "MALFORMED_SEAL")
    add("envelope without a signature", "request", {k: v for k, v in good.items() if k != "signature"}, "MALFORMED_SEAL")
    add("empty signature", "request", {**good, "signature": ""}, "MALFORMED_SEAL")
    add("base64 with a line break", "request", {**good, "payload": good["payload"] + "\n"}, "MALFORMED_SEAL")
    add("url-safe base64", "request", {**good, "signature": "-_" + good["signature"][2:]}, "MALFORMED_SEAL")
    add("base64 without padding", "request", {**good, "signature": good["signature"].rstrip("=")}, "MALFORMED_SEAL")
    add("second spelling of the same bytes", "request", {**good, "signature": _other_spelling(good["signature"])}, "MALFORMED_SEAL")
    add("payload too large", "request", raw("request", " " * (16 * 1024 + 1)), "MALFORMED_SEAL")

    add("unknown key", "request", seal("request", request(), STRANGER), "UNKNOWN_KEY")
    add("kid of a built-in property", "request", {**good, "kid": "constructor"}, "UNKNOWN_KEY")
    add("revoked key", "request", seal("request", request(), MIMIR_STOLEN), "KEY_REVOKED")
    add("revoked key, old record", "record", seal("record", record(), MIMIR_STOLEN), "KEY_REVOKED")
    add("retiring key, new request", "request", seal("request", request(), MIMIR_OLD), "KEY_RETIRING")
    add("retiring key, waiting record", "record", seal("record", record(), MIMIR_OLD))
    add("agent grants itself a right", "authorization", seal("authorization", authorization(), MIMIR), "WRONG_ROLE")
    add("agent attests for itself", "attestation", seal("attestation", attestation(), MIMIR), "WRONG_ROLE")
    add("runtime speaks as an agent", "request", seal("request", request(), MAIN), "WRONG_ROLE")

    add("another agent's kid", "request", {**good, "kid": HUGIN.kid}, "BAD_SIGNATURE")
    add("changed content", "request",
        {**good, "payload": base64.b64encode(json.dumps(request(resource="data/room/skarb")).encode()).decode()}, "BAD_SIGNATURE")
    add("record passed as a request", "request", seal("record", record(), MIMIR), "BAD_SIGNATURE")
    add("request passed as a record", "record", good, "BAD_SIGNATURE")
    add("another agent as subject", "request", seal("request", request(subject="hugin"), MIMIR), "WRONG_SUBJECT")
    add("another agent as author of a record", "record", seal("record", record(subject="hugin"), MIMIR), "WRONG_SUBJECT")
    add("IPC office grants a right to data", "authorization", seal("authorization", authorization(), IPC), "WRONG_OFFICE")
    add("data office grants a right to IPC", "authorization",
        seal("authorization", authorization(resource="ipc/agents_manager_runtime", actions=["call"]), DATA), "WRONG_OFFICE")

    bad = "MALFORMED_PAYLOAD"
    text = to_payload(request()).decode()
    add("not JSON", "request", raw("request", "{"), bad)
    add("empty payload", "request", raw("request", ""), bad)
    add("JSON list", "request", raw("request", "[]"), bad)
    add("not UTF-8", "request", raw("request", b"\xff" + text.encode()), bad)
    add("byte order mark", "request", raw("request", b"\xef\xbb\xbf" + text.encode()), bad)
    add("NaN", "request", raw("request", text.replace(str(NOW + 60), "NaN")), bad)
    add("Infinity", "request", raw("request", text.replace(str(NOW + 60), "Infinity")), bad)
    add("one spelling", "request", raw("request", text))
    field = '"resource":"data/room/sejm/thread/42"'
    for name, spelling in {
        "time written as 1800000060.0": text.replace(str(NOW + 60), f"{NOW + 60}.0"),
        "time with a power of ten": text.replace(str(NOW + 60), "1.80000006e9"),
        "time rounded to a whole second": text.replace(str(NOW + 60), f"{NOW + 60}.00000000001"),
        "time above 2^53": text.replace(str(NOW + 60), "9007199254740993"),
        "time with a leading zero": text.replace(str(NOW + 60), f"0{NOW + 60}"),
        "a field given twice": text.replace(field, f'{field},"resource":"data/room/skarb"'),
        "a field given twice, the same value": text.replace(field, f"{field},{field}"),
        "a field given twice, the second one escaped": text.replace(field, field + ',"\\u0072esource":"data/room/skarb"'),
        "an escaped letter": text.replace("sejm", "\\u0073ejm"),
        "half of a pair that makes one character": text.replace("sejm", "\\ud800ejm"),
        # JavaScript moves such a field to the front, Python leaves it where it was.
        "a field named like a number": text[:-1] + ',"10":1}',
        "an escaped slash": text.replace("data/room", "data\\/room"),
        "a space after a comma": text.replace(",", ", ", 1),
        "a line break at the end": text + "\n",
    }.items():
        assert spelling != text, name
        add(name, "request", raw("request", spelling), bad)
    # Not read at the clock of the other cases, so that only the spelling can be at fault.
    add("zero written as -0", "request", raw("request", to_payload(request(iat=0, exp=60)).decode().replace('"iat":0', '"iat":-0')), bad, now=0)
    add("fraction of a second", "request", raw("request", text.replace(str(NOW + 60), f"{NOW + 60}.5")), bad)
    add("number too large", "request", raw("request", text.replace(str(NOW + 60), "1e400")), bad)
    for name, changes in {
        "time as text": {"exp": str(NOW + 60)}, "time as true": {"iat": True}, "negative time": {"iat": -1},
        "exp equal to iat": {"exp": NOW}, "unknown field": {"admin": True}, "star as an action": {"action": "*"},
        "unknown action": {"action": "destroy"}, "action as a list": {"action": ["append"]},
        "resource with ..": {"resource": "data/room/../ledger"}, "resource with a double slash": {"resource": "data//room"},
        "resource with a trailing slash": {"resource": "data/room/"}, "resource with a capital": {"resource": "data/Room"},
        "resource with a line break": {"resource": "data/room\n"}, "resource with a Polish letter": {"resource": "data/izbą"},
        "resource with a percent-encoded slash": {"resource": "data/room/sejm%2Fx"},
        "resource with percent-encoded dots": {"resource": "data/room/%2e%2e/x"},
        "resource with a percent-encoded letter": {"resource": "data/room/sej%6D"},
        "resource with a Cyrillic letter": {"resource": "data/room/s\u0435jm"},
        "resource with a full-width letter": {"resource": "data/room/\uff53ejm"},
        "resource with a composed letter": {"resource": "data/room/\u017c"},
        "resource with a combining mark": {"resource": "data/room/z\u0307"},
        "resource with a zero-width space": {"resource": "data/room/se\u200bjm"},
        "resource with a null character": {"resource": "data/room/sejm\0"},
        "resource with a leading slash": {"resource": "/data/room"}, "resource part of a dash": {"resource": "data/room/-"},
        "resource part too long": {"resource": "data/room/" + "a" * 65},
        "resource outside the offices": {"resource": "etc/passwd"}, "empty resource": {"resource": ""},
        "resource too deep": {"resource": "data" + "/a" * 12}, "subject with a line break": {"subject": "mimir\n"},
        "empty operationId": {"operationId": ""}, "sha in capitals": {"bodySha256": SHA.upper()},
        "short sha": {"bodySha256": SHA[:-1]},
    }.items():
        add(name, "request", unchecked("request", request(**changes)), bad)
    add("deepest allowed resource", "request", unchecked("request", request(resource="data" + "/a" * 11)))
    add("longest allowed resource part", "request", unchecked("request", request(resource="data/room/" + "a" * 64)))
    add("missing sessionId", "request", unchecked("request", {k: v for k, v in request().items() if k != "sessionId"}), bad)
    add("record number zero", "record", unchecked("record", record(seq=0)), bad)
    for name, changes in {
        "authorization without actions": {"actions": []}, "authorization for everything": {"actions": ["*"]},
        "the same action twice": {"actions": ["append", "append"]}, "authorization without a scope": {"scope": "all"},
        "authorization without a resource": {"resource": ""}, "zero uses": {"maxUses": 0},
        "granted from above by nobody": {"approvedBy": "nobody"},
        "granted from above, yet with a request": {"requestId": "w-1"},
        "requested without a request": {"origin": "requested"},
        "automat lifts a ban": {"origin": "requested", "requestId": "w-1", "approvedBy": "automat", "overrides": ["b-1"]},
    }.items():
        add(name, "authorization", unchecked("authorization", authorization(**changes), DATA), bad)

    add("last second", "request", good, now=NOW + 59)
    add("first second after", "request", good, "EXPIRED", now=NOW + 60)
    add("clock behind by 30 s", "request", good, now=NOW - 30)
    add("clock behind by 31 s", "request", good, "NOT_YET_VALID", now=NOW - 31)
    add("longest request", "request", seal("request", request(exp=NOW + 120), MIMIR))
    add("request living too long", "request", seal("request", request(exp=NOW + 121), MIMIR), "LIFETIME_TOO_LONG")
    add("expired authorization", "authorization", seal("authorization", authorization(), DATA), "EXPIRED", now=NOW + 3600)
    add("eternal authorization", "authorization",
        seal("authorization", authorization(exp=NOW + 367 * 86400), DATA), "LIFETIME_TOO_LONG")
    add("record from years ago", "record", seal("record", record(), MIMIR), now=NOW + 10 * 366 * 86400)
    add("record from the future", "record", seal("record", record(createdAt=NOW + 31), MIMIR), "NOT_YET_VALID")
    return cases


LEDGER = {"resource": "data/ledger", "actions": ["change", "delete"], "who": "everyone", "reason": "the ledger is only appended to"}
FOREIGN_MEMORY = {"resource": "data/memory/agent", "actions": ["*"], "who": "not_owner", "reason": "another agent's memory"}
RIGHT = {"subject": "mimir", "actions": ["read", "append"], "scope": "subtree", "resource": "data/room/sejm"}
BAN = {"banId": "b-1", "subject": "*", "actions": ["append"], "resource": "data/room/sejm/thread/42", "reason": "closed thread"}


def configurations() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []

    def add(name: str, kind: str, value: Any, expect: str = "INVALID") -> None:
        cases.append({"name": name, "kind": kind, "value": value, "expect": expect})

    add("absent barrier", "barrier", None, "OFF")
    add("disabled barrier", "barrier", {"enabled": False}, "OFF")
    add("disabled barrier with rules", "barrier", {"enabled": False, "rules": [LEDGER]}, "OFF")
    add("enabled barrier", "barrier", {"enabled": True, "rules": [LEDGER, FOREIGN_MEMORY]}, "ON")
    add("enabled without rules", "barrier", {"enabled": True, "rules": []})
    add("enabled without the list", "barrier", {"enabled": True})
    add("empty barrier", "barrier", {})
    add("switch as text", "barrier", {"enabled": "false", "rules": [LEDGER]})
    add("typo in the barrier", "barrier", {"enabled": True, "rulse": [LEDGER]})
    add("rules as an object", "barrier", {"enabled": True, "rules": LEDGER})
    add("typo in a rule of a disabled barrier", "barrier", {"enabled": False, "rules": [{**LEDGER, "who": "all"}]})
    for name, rule in {
        "typo in a field": {**{k: v for k, v in LEDGER.items() if k != "actions"}, "action": ["delete"]},
        "typo in an action": {**LEDGER, "actions": ["remove"]}, "no actions": {**LEDGER, "actions": []},
        "actions as text": {**LEDGER, "actions": "delete"}, "empty resource": {**LEDGER, "resource": ""},
        "star in a resource": {**LEDGER, "resource": "data/*"}, "no reason": {**LEDGER, "reason": " "},
        "unknown who": {**LEDGER, "who": "owner"}, "rule as text": "data/ledger",
    }.items():
        add(f"rule: {name}", "barrier", {"enabled": True, "rules": [LEDGER, rule]})

    add("right", "basic_right", RIGHT, "OK")
    add("right to one's own branch", "basic_right", {**RIGHT, "subject": "*", "resource": "data/memory/agent/{subject}"}, "OK")
    add("right without a scope", "basic_right", {k: v for k, v in RIGHT.items() if k != "scope"})
    add("right with a wrong scope", "basic_right", {**RIGHT, "scope": "all"})
    add("right to nothing", "basic_right", {**RIGHT, "resource": ""})
    add("right with half a placeholder", "basic_right", {**RIGHT, "resource": "data/memory/agent-{subject}"})
    add("right of a wrong subject", "basic_right", {**RIGHT, "subject": "Mimir"})
    add("ban", "ban", BAN, "OK")
    add("ban without a number", "ban", {k: v for k, v in BAN.items() if k != "banId"})
    add("ban without a reason", "ban", {**BAN, "reason": ""})
    public = MIMIR.public("agent", "mimir").to_mapping()
    add("key", "key", public, "OK")
    add("key under another kid", "key", {**public, "kid": HUGIN.kid})
    add("key in an unknown state", "key", {**public, "state": "new"})
    add("key in an unknown role", "key", {**public, "role": "admin"})
    add("office key of an unknown office", "key", {**public, "role": "office", "owner": "mimir"})
    add("key too short", "key", {**public, "publicKey": "AAAA"})
    return cases


def decisions() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    barrier = {"enabled": True, "rules": [LEDGER, FOREIGN_MEMORY]}
    rights = [RIGHT, {"subject": "*", "actions": ["read", "append", "change"], "scope": "subtree", "resource": "data/memory/agent/{subject}"},
              {"subject": "*", "actions": ["*"], "scope": "exact", "resource": "data/room/jarmark"}]

    def add(name: str, expect: str, resource: str, action: str = "append", *, bans: list | None = None, grants: list | None = None,
            grant: str | None = None, reservation: bool = False, subject: str = "mimir", kid: str | None = MIMIR.kid,
            body: str | None = SHA, switch: dict | None = barrier) -> None:
        cases.append({
            "name": name, "barrier": switch, "basicRights": rights, "bans": bans or [], "authorizations": grants or [],
            "question": {"subject": subject, "action": action, "resource": resource, "subjectKid": kid, "bodySha256": body},
            "expect": expect, "grantId": grant, "reservationRequired": reservation,
        })

    thread = "data/room/sejm/thread/42"
    lifting = authorization(overrides=["b-1"])
    add("basic right", "basic_right", thread)
    add("basic right does not give another action", "NO_RIGHT", thread, "delete")
    add("another agent's basic right", "NO_RIGHT", thread, subject="hugin", kid=HUGIN.kid)
    add("similar name is another room", "NO_RIGHT", "data/room/sejmik/thread/42")
    add("exact right to the room", "basic_right", "data/room/jarmark", "manage")
    add("exact right does not reach below", "NO_RIGHT", "data/room/jarmark/thread/1", "manage")
    add("own memory", "basic_right", "data/memory/agent/mimir/notes")
    add("not a resource", "NO_RIGHT", "data/room/sejm/../skarb")

    add("ban beats the basic right", "BANNED", thread, bans=[BAN])
    add("ban of another action", "basic_right", thread, "read", bans=[BAN])
    add("ban of a neighbouring thread", "basic_right", "data/room/sejm/thread/421", bans=[BAN])
    add("ban of somebody else", "basic_right", thread, bans=[{**BAN, "subject": "hugin"}])
    add("authorization lifts the ban it names", "authorization", thread, bans=[BAN], grants=[lifting], grant="g-1")
    add("authorization does not lift a ban it does not name", "BANNED", thread, bans=[BAN], grants=[authorization()])
    add("a newer ban wins", "BANNED", thread, bans=[BAN, {**BAN, "banId": "b-2"}], grants=[lifting])
    add("authorization naming both bans", "authorization", thread, bans=[BAN, {**BAN, "banId": "b-2"}],
        grants=[authorization(overrides=["b-1", "b-2"])], grant="g-1")
    add("two authorizations do not add up", "BANNED", thread, bans=[BAN, {**BAN, "banId": "b-2"}],
        grants=[lifting, authorization(grantId="g-2", overrides=["b-2"])])

    skarb = authorization(resource="data/room/skarb")
    add("authorization gives a new right", "authorization", "data/room/skarb/thread/1", grants=[skarb], grant="g-1")
    add("authorization for one resource", "NO_RIGHT", "data/room/skarb/thread/1", grants=[{**skarb, "scope": "exact"}])
    add("authorization for another action", "NO_RIGHT", "data/room/skarb/thread/1", "delete", grants=[skarb])
    add("authorization of another agent", "NO_RIGHT", "data/room/skarb/thread/1", subject="hugin", kid=HUGIN.kid, grants=[skarb])
    add("authorization tied to another key", "NO_RIGHT", "data/room/skarb/thread/1", kid=MIMIR_OLD.kid, grants=[skarb])
    add("keyless authorization with a sealed request", "NO_RIGHT", "data/room/skarb/thread/1", grants=[{**skarb, "subjectKid": None}])
    add("authorization that does not fit leaves the basic right", "basic_right", thread, grants=[skarb])
    add("one exact text", "authorization", "data/room/skarb/thread/1", grants=[{**skarb, "bodySha256": SHA, "maxUses": 1}],
        grant="g-1", reservation=True)
    add("another text", "NO_RIGHT", "data/room/skarb/thread/1", grants=[{**skarb, "bodySha256": SHA}], body=sha256_hex(b"other"))
    add("text not given", "NO_RIGHT", "data/room/skarb/thread/1", grants=[{**skarb, "bodySha256": SHA}], body=None)
    add("a grant without a limit goes first", "authorization", "data/room/skarb/thread/1",
        grants=[{**skarb, "maxUses": 1}, {**skarb, "grantId": "g-2"}], grant="g-2")

    everything = authorization(resource="data", actions=["read", "append", "change", "delete", "manage"], overrides=["b-1"])
    add("barrier beats a full authorization", "HARD_BARRIER", "data/ledger/2026/1", "delete", grants=[everything])
    add("barrier on the branch itself", "HARD_BARRIER", "data/ledger", "delete", grants=[everything])
    add("barrier leaves other actions", "authorization", "data/ledger/2026/1", grants=[everything], grant="g-1")
    add("barrier: another agent's memory", "HARD_BARRIER", "data/memory/agent/hugin/notes", "read", grants=[everything])
    add("barrier: the branch above all memories", "HARD_BARRIER", "data/memory/agent", "read", grants=[everything])
    add("barrier: own memory stays open", "authorization", "data/memory/agent/mimir/notes", "delete", grants=[everything], grant="g-1")
    add("barrier: similar name is another agent", "HARD_BARRIER", "data/memory/agent/mimir2/notes", "read", grants=[everything])
    add("without a barrier", "authorization", "data/ledger/2026/1", "delete", grants=[everything], grant="g-1", switch=None)
    return cases


def deliveries() -> list[dict[str, Any]]:
    """Run in this order on one replay guard started at NOW."""
    def case(name: str, expect: str = "OK", now: int = NOW, aud: str = "forum_ministerium", body: bytes = BODY, **changes: Any) -> dict[str, Any]:
        return {"name": name, "document": request(**changes), "aud": aud, "body": body.decode(), "now": now, "expect": expect}

    return [
        case("another service", "WRONG_AUDIENCE", aud="mail_ministerium"),
        case("another content", "BODY_MISMATCH", body=b"Waszmosc"),
        case("first time"), case("second time", "REPLAYED"), case("the same number, later", "REPLAYED", now=NOW + 59),
        # The guard forgets a number at this very second, so the request may no longer count, whenever it was opened.
        case("the same number as its minute ends", "EXPIRED", now=NOW + 60),
        case("another number", operationId="op-2"), case("the same number of another agent", subject="hugin"),
        case("older than the service", "REPLAYED", operationId="op-3", iat=NOW - 1),
    ]


def _other_spelling(text: str) -> str:
    """The last character before "==" carries four unused bits."""
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    body = text.rstrip("=")
    return body[:-1] + alphabet[alphabet.index(body[-1]) ^ 1] + text[len(body):]


def build() -> str:
    content = {"about": "Written by lib/authorization/tests/build_vectors.py. Do not edit.", "startedAt": NOW,
               "keys": [public.to_mapping() for public in KEYS], "seals": seals(), "configurations": configurations(),
               "decisions": decisions(), "deliveries": deliveries()}
    return json.dumps(content, ensure_ascii=False, indent=1) + "\n"


if __name__ == "__main__":
    TARGET.write_text(build(), encoding="utf-8")
    print(TARGET)
