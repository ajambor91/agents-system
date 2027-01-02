/** Public keys and their states. */

import { createHash, createPublicKey, verify, type KeyObject } from "node:crypto";
import { KEY_STATES, OFFICES, SEGMENT, SUBJECT, type KeyState, type Role } from "./consts.ts";
import { fromBase64 } from "./encoding.ts";
import { ConfigurationInvalid } from "./errors.ts";
import { hasExactly, isOneOf, matches } from "./values.ts";

const OWNERS = new Map<unknown, (owner: unknown) => boolean>([
  ["agent", (owner) => matches(SUBJECT, owner)],
  ["runtime", (owner) => matches(SEGMENT, owner)],
  ["office", (owner) => isOneOf(OFFICES, owner)],
]);

export function kidOf(rawPublicKey: Uint8Array): string {
  return createHash("sha256").update(rawPublicKey).digest("hex").slice(0, 32);
}

export class PublicKey {
  readonly kid: string;
  readonly role: Role;
  readonly owner: string;
  readonly state: KeyState;
  readonly #key: KeyObject;

  constructor(entry: unknown) {
    if (!hasExactly(entry, ["kid", "role", "owner", "state", "publicKey"])) {
      throw new ConfigurationInvalid("A key needs exactly: kid, role, owner, state, publicKey");
    }
    const isOwner = OWNERS.get(entry.role);
    if (isOwner === undefined) throw new ConfigurationInvalid(`Unknown key role: ${String(entry.role)}`);
    if (!isOwner(entry.owner)) throw new ConfigurationInvalid(`Wrong owner of a ${String(entry.role)} key: ${String(entry.owner)}`);
    if (!isOneOf(KEY_STATES, entry.state)) throw new ConfigurationInvalid(`Unknown key state: ${String(entry.state)}`);
    const raw = fromBase64(entry.publicKey);
    if (raw === null || raw.length !== 32) throw new ConfigurationInvalid(`Key of ${String(entry.owner)}: publicKey must be 32 bytes in base64`);
    if (entry.kid !== kidOf(raw)) throw new ConfigurationInvalid(`Key of ${String(entry.owner)}: kid does not belong to this public key`);
    this.kid = entry.kid as string;
    this.role = entry.role as Role;
    this.owner = entry.owner as string;
    this.state = entry.state as KeyState;
    this.#key = createPublicKey({ key: { kty: "OKP", crv: "Ed25519", x: raw.toString("base64url") }, format: "jwk" });
  }

  verifies(signature: Uint8Array, message: Uint8Array): boolean {
    return verify(null, message, this.#key, signature);
  }
}

/** Public keys by kid. Loading fails on any wrong entry. */
export class KeyRegistry {
  readonly #keys = new Map<string, PublicKey>();

  constructor(entries: Iterable<unknown>) {
    for (const entry of entries) {
      const key = new PublicKey(entry);
      if (this.#keys.has(key.kid)) throw new ConfigurationInvalid(`The same key twice: ${key.kid}`);
      this.#keys.set(key.kid, key);
    }
  }

  get(kid: string): PublicKey | undefined {
    return this.#keys.get(kid);
  }

  /** Everybody who has such a key and signs with it now. */
  activeOwners(role: Role): string[] {
    return [...this.#keys.values()].filter((key) => key.role === role && key.state === "active").map((key) => key.owner);
  }

  revoked(): Set<string> {
    return new Set([...this.#keys.values()].filter((key) => key.state === "revoked").map((key) => key.kid));
  }

  /** The key an account signs with now. */
  activeKeyOf(role: Role, owner: string): PublicKey | undefined {
    return [...this.#keys.values()].find((key) => key.role === role && key.owner === owner && key.state === "active");
  }
}
