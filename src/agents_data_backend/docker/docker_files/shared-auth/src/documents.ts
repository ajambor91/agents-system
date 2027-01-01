/** Shape of the four sealed documents. An unknown or missing field makes a document invalid. */

import { ACTIONS, IDENTIFIER, KID, SCOPES, SEGMENT, SHA256, SUBJECT, type DocumentType } from "./consts.ts";
import { Refused } from "./errors.ts";
import { isResource } from "./resources.ts";
import { hasExactly, isOneOf, matches } from "./values.ts";

export interface RequestDocument {
  subject: string;
  aud: string;
  action: string;
  resource: string;
  bodySha256: string;
  operationId: string;
  sessionId: string | null;
  iat: number;
  exp: number;
}

export interface RecordDocument {
  subject: string;
  resource: string;
  recordId: string;
  kind: string;
  seq: number;
  createdAt: number;
  bodySha256: string;
}

export interface AttestationDocument extends Omit<RequestDocument, "sessionId"> {
  uid: number;
}

export interface AuthorizationDocument {
  grantId: string;
  subject: string;
  subjectKid: string | null;
  actions: string[];
  resource: string;
  scope: "exact" | "subtree";
  origin: "granted" | "requested";
  approvedBy: "human" | "automat" | "nobody";
  requestId: string | null;
  overrides: string[];
  bodySha256: string | null;
  maxUses: number | null;
  iat: number;
  exp: number;
}

export interface Documents {
  request: RequestDocument;
  record: RecordDocument;
  attestation: AttestationDocument;
  authorization: AuthorizationDocument;
}

type Check = (value: unknown) => boolean;

const matching = (pattern: RegExp): Check => (value) => matches(pattern, value);
const oneOf = (...values: string[]): Check => (value) => isOneOf(values, value);
const orNull = (check: Check): Check => (value) => value === null || check(value);
const integer = (minimum: number): Check => (value) => Number.isSafeInteger(value) && (value as number) >= minimum;
const listOf = (check: Check, minimum: number): Check => (value) =>
  Array.isArray(value) && value.length >= minimum && value.length <= 64 && value.every(check) && new Set(value).size === value.length;

const subject = matching(SUBJECT);
const segment = matching(SEGMENT);
const identifier = matching(IDENTIFIER);
const sha256 = matching(SHA256);
const action = oneOf(...ACTIONS);
const time = integer(0);

const FIELDS: Readonly<Record<DocumentType, Readonly<Record<string, Check>>>> = {
  request: {
    subject, aud: segment, action, resource: isResource, bodySha256: sha256,
    operationId: identifier, sessionId: orNull(identifier), iat: time, exp: time,
  },
  record: {
    subject, resource: isResource, recordId: identifier, kind: segment, seq: integer(1), createdAt: time, bodySha256: sha256,
  },
  attestation: {
    subject, uid: integer(0), aud: segment, action, resource: isResource, bodySha256: sha256,
    operationId: identifier, iat: time, exp: time,
  },
  authorization: {
    grantId: identifier, subject, subjectKid: orNull(matching(KID)), actions: listOf(action, 1), resource: isResource,
    scope: oneOf(...SCOPES), origin: oneOf("granted", "requested"), approvedBy: oneOf("human", "automat", "nobody"),
    requestId: orNull(identifier), overrides: listOf(identifier, 0), bodySha256: orNull(sha256), maxUses: orNull(integer(1)),
    iat: time, exp: time,
  },
};

/** ignoreBOM keeps a byte order mark in the text, so that JSON.parse refuses it. */
const UTF8 = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });

/**
 * The document, or Refused MALFORMED_PAYLOAD. Only one spelling is accepted, the one JSON.stringify writes.
 * Any other, such as a field given twice, could mean something else to another parser, although the seal holds.
 */
export function parseDocument<T extends DocumentType>(type: T, payload: Uint8Array): Documents[T] {
  let document: unknown;
  try {
    document = JSON.parse(UTF8.decode(payload));
  } catch {
    throw new Refused("MALFORMED_PAYLOAD", "The document is not a JSON object in UTF-8");
  }
  const checked = checkDocument(type, document);
  if (!Buffer.from(JSON.stringify(checked)).equals(payload)) {
    throw new Refused("MALFORMED_PAYLOAD", "The document is not in its only accepted spelling");
  }
  return checked;
}

export function checkDocument<T extends DocumentType>(type: T, document: unknown): Documents[T] {
  const fields = FIELDS[type];
  if (!hasExactly(document, Object.keys(fields))) throw new Refused("MALFORMED_PAYLOAD", `Wrong set of fields in ${type}`);
  for (const [name, isValid] of Object.entries(fields)) {
    if (!isValid(document[name])) throw new Refused("MALFORMED_PAYLOAD", `Wrong value of ${type}.${name}`);
  }
  if ("exp" in document && (document.exp as number) <= (document.iat as number)) {
    throw new Refused("MALFORMED_PAYLOAD", `${type}: exp must be later than iat`);
  }
  if (type === "authorization") checkAuthorization(document as unknown as AuthorizationDocument);
  return document as unknown as Documents[T];
}

function checkAuthorization(document: AuthorizationDocument): void {
  if (document.origin === "granted" && (document.approvedBy !== "human" || document.requestId !== null)) {
    throw new Refused("MALFORMED_PAYLOAD", "A right granted from above comes from a human and has no request");
  }
  if (document.origin === "requested" && document.requestId === null) {
    throw new Refused("MALFORMED_PAYLOAD", "A requested right names its request");
  }
  if (document.overrides.length > 0 && document.approvedBy !== "human") {
    throw new Refused("MALFORMED_PAYLOAD", "Only a human lifts a ban");
  }
}
