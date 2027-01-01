"""Constants of AUTHORIZATION_CONTRACT.md, version 1. Keep equal to shared/lib/auth/src/consts.ts."""

import re

SEAL_DOMAIN = "agents-system:{type}:v1\n"
MAX_PAYLOAD_BYTES = 16 * 1024
MAX_SAFE_INTEGER = 2**53 - 1

CLOCK_SKEW_SECONDS = 30
MAX_REQUEST_SECONDS = 120
MAX_AUTHORIZATION_SECONDS = 366 * 24 * 3600

REQUEST = "request"
RECORD = "record"
ATTESTATION = "attestation"
AUTHORIZATION = "authorization"

# Which key role may seal which document.
ROLE_OF_TYPE = {REQUEST: "agent", RECORD: "agent", ATTESTATION: "runtime", AUTHORIZATION: "office"}

ACTIVE = "active"
RETIRING = "retiring"
REVOKED = "revoked"
KEY_STATES = (ACTIVE, RETIRING, REVOKED)
# Documents that outlive the key's working time; a retiring key still opens them.
LASTING_TYPES = (RECORD, AUTHORIZATION)

ACTIONS = ("read", "append", "change", "delete", "manage", "call")
ANY_ACTION = "*"
ANYONE = "*"
SUBJECT_PLACEHOLDER = "{subject}"
EXACT = "exact"
SUBTREE = "subtree"
SCOPES = (EXACT, SUBTREE)
OFFICES = ("ipc", "data")

MAX_RESOURCE_SEGMENTS = 12
MAX_RESOURCE_CHARACTERS = 512

# Always used with fullmatch: "$" would accept a trailing newline.
SEGMENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
SUBJECT = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
SHA256 = re.compile(r"[0-9a-f]{64}")
KID = re.compile(r"[0-9a-f]{32}")
