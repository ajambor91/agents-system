/** Open a sealed document. The services only check seals; they hold no signing key. */

import {
  CLOCK_SKEW_SECONDS, LASTING_TYPES, MAX_AUTHORIZATION_SECONDS, MAX_PAYLOAD_BYTES, MAX_REQUEST_SECONDS, ROLE_OF_TYPE, type DocumentType,
} from "./consts.ts";
import {
  parseDocument, type AuthorizationDocument, type Documents, type RecordDocument, type RequestDocument,
} from "./documents.ts";
import { fromBase64 } from "./encoding.ts";
import { Refused } from "./errors.ts";
import type { KeyRegistry, PublicKey } from "./keys.ts";
import { hasExactly } from "./values.ts";

/** A document whose seal holds, and the key that sealed it. */
export interface Opened<T extends DocumentType> {
  readonly document: Documents[T];
  readonly key: PublicKey;
}

/** The document, or Refused. The checks go in the contract's order (chapter 8). */
export function openSeal<T extends DocumentType>(type: T, sealed: unknown, keys: KeyRegistry, now: number): Opened<T> {
  if (!hasExactly(sealed, ["kid", "payload", "signature"]) || typeof sealed.kid !== "string") throw new Refused("MALFORMED_SEAL");
  const payload = fromBase64(sealed.payload);
  const signature = fromBase64(sealed.signature);
  if (payload === null || signature === null || signature.length !== 64 || payload.length > MAX_PAYLOAD_BYTES) {
    throw new Refused("MALFORMED_SEAL");
  }

  const key = keys.get(sealed.kid);
  if (key === undefined) throw new Refused("UNKNOWN_KEY");
  if (key.state === "revoked") throw new Refused("KEY_REVOKED");
  if (key.state !== "active" && !LASTING_TYPES.includes(type)) throw new Refused("KEY_RETIRING");
  if (key.role !== ROLE_OF_TYPE[type]) throw new Refused("WRONG_ROLE");
  if (!key.verifies(signature, Buffer.concat([Buffer.from(`agents-system:${type}:v1\n`), payload]))) throw new Refused("BAD_SIGNATURE");

  const document = parseDocument(type, payload);
  checkOwner(type, document, key);
  checkTime(type, document, now);
  return { document, key };
}

function checkOwner(type: DocumentType, document: Documents[DocumentType], key: PublicKey): void {
  if (key.role === "agent" && document.subject !== key.owner) throw new Refused("WRONG_SUBJECT");
  if (type === "authorization" && document.resource.split("/")[0] !== key.owner) throw new Refused("WRONG_OFFICE");
}

function checkTime(type: DocumentType, document: Documents[DocumentType], now: number): void {
  const issued = type === "record" ? (document as RecordDocument).createdAt : (document as RequestDocument).iat;
  if (issued > now + CLOCK_SKEW_SECONDS) throw new Refused("NOT_YET_VALID");
  if (type === "record") return;
  const { iat, exp } = document as RequestDocument | AuthorizationDocument;
  if (now >= exp) throw new Refused("EXPIRED");
  if (exp - iat > (type === "authorization" ? MAX_AUTHORIZATION_SECONDS : MAX_REQUEST_SECONDS)) throw new Refused("LIFETIME_TOO_LONG");
}
