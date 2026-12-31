"""Public keys and their states, and the private key of one signer."""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .consts import KEY_STATES, OFFICES, SEGMENT, SUBJECT
from .encoding import from_base64, to_base64
from .exceptions import ConfigurationInvalid

_OWNERS = {"agent": SUBJECT.fullmatch, "runtime": SEGMENT.fullmatch, "office": OFFICES.__contains__}


def kid_of(raw_public_key: bytes) -> str:
    return hashlib.sha256(raw_public_key).hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class PublicKey:
    kid: str
    role: str
    owner: str
    state: str
    raw: bytes

    @classmethod
    def from_mapping(cls, entry: Any) -> PublicKey:
        if not isinstance(entry, Mapping) or set(entry) != {"kid", "role", "owner", "state", "publicKey"}:
            raise ConfigurationInvalid("A key needs exactly: kid, role, owner, state, publicKey")
        role, owner, state = entry["role"], entry["owner"], entry["state"]
        if not isinstance(role, str) or role not in _OWNERS:
            raise ConfigurationInvalid(f"Unknown key role: {role!r}")
        if not isinstance(owner, str) or not _OWNERS[role](owner):
            raise ConfigurationInvalid(f"Wrong owner of a {role} key: {owner!r}")
        if state not in KEY_STATES:
            raise ConfigurationInvalid(f"Unknown key state: {state!r}")
        raw = from_base64(entry["publicKey"])
        if raw is None or len(raw) != 32:
            raise ConfigurationInvalid(f"Key of {owner}: publicKey must be 32 bytes in base64")
        if entry["kid"] != kid_of(raw):
            raise ConfigurationInvalid(f"Key of {owner}: kid does not belong to this public key")
        return cls(kid=entry["kid"], role=role, owner=owner, state=state, raw=raw)

    def to_mapping(self) -> dict[str, str]:
        return {"kid": self.kid, "role": self.role, "owner": self.owner, "state": self.state,
                "publicKey": to_base64(self.raw)}

    def verifies(self, signature: bytes, message: bytes) -> bool:
        try:
            Ed25519PublicKey.from_public_bytes(self.raw).verify(signature, message)
        except (InvalidSignature, ValueError):
            return False
        return True


class KeyRegistry:
    """Public keys by kid. Loading fails on any wrong entry."""

    def __init__(self, entries: Iterable[Any]) -> None:
        self._keys: dict[str, PublicKey] = {}
        for entry in entries:
            key = PublicKey.from_mapping(entry)
            if key.kid in self._keys:
                raise ConfigurationInvalid(f"The same key twice: {key.kid}")
            self._keys[key.kid] = key

    def __iter__(self) -> Iterator[PublicKey]:
        return iter(self._keys.values())

    def get(self, kid: str) -> PublicKey | None:
        return self._keys.get(kid)


class SigningKey:
    """One private key. Its repr shows only the kid."""

    def __init__(self, private_key: Ed25519PrivateKey) -> None:
        self._private_key = private_key
        self.raw_public = private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.kid = kid_of(self.raw_public)

    def __repr__(self) -> str:
        return f"SigningKey(kid={self.kid})"

    @classmethod
    def generate(cls) -> SigningKey:
        return cls(Ed25519PrivateKey.generate())

    @classmethod
    def from_seed(cls, seed: bytes) -> SigningKey:
        return cls(Ed25519PrivateKey.from_private_bytes(seed))

    @classmethod
    def from_text(cls, text: str) -> SigningKey:
        """The content of a private key file: the seed in base64."""
        seed = from_base64(text.strip())
        if seed is None or len(seed) != 32:
            raise ConfigurationInvalid("A private key file holds 32 bytes in base64")
        return cls.from_seed(seed)

    def to_text(self) -> str:
        seed = self._private_key.private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
        return base64.b64encode(seed).decode("ascii") + "\n"

    def public(self, role: str, owner: str, state: str = "active") -> PublicKey:
        return PublicKey.from_mapping({"kid": self.kid, "role": role, "owner": owner, "state": state,
                                       "publicKey": to_base64(self.raw_public)})

    def sign(self, message: bytes) -> bytes:
        return self._private_key.sign(message)
