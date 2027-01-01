/** Constants of AUTHORIZATION_CONTRACT.md, version 1. Keep equal to src/lib/authorization/consts.py. */

export const MAX_PAYLOAD_BYTES = 16 * 1024;
export const CLOCK_SKEW_SECONDS = 30;
export const MAX_REQUEST_SECONDS = 120;
export const MAX_AUTHORIZATION_SECONDS = 366 * 24 * 3600;

export type DocumentType = "request" | "record" | "attestation" | "authorization";
export type Role = "agent" | "runtime" | "office";
export type KeyState = "active" | "retiring" | "revoked";

/** Which key role may seal which document. */
export const ROLE_OF_TYPE: Readonly<Record<DocumentType, Role>> = {
  request: "agent",
  record: "agent",
  attestation: "runtime",
  authorization: "office",
};
export const KEY_STATES: readonly string[] = ["active", "retiring", "revoked"];
/** Documents that outlive the key's working time; a retiring key still opens them. */
export const LASTING_TYPES: readonly DocumentType[] = ["record", "authorization"];

export const ACTIONS: readonly string[] = ["read", "append", "change", "delete", "manage", "call"];
export const ANY_ACTION = "*";
export const ANYONE = "*";
export const SUBJECT_PLACEHOLDER = "{subject}";
export const SCOPES: readonly string[] = ["exact", "subtree"];
export const OFFICES: readonly string[] = ["ipc", "data"];

export const MAX_RESOURCE_SEGMENTS = 12;
export const MAX_RESOURCE_CHARACTERS = 512;

export const SEGMENT = /^[a-z0-9][a-z0-9_-]{0,63}$/;
export const SUBJECT = /^[a-z_][a-z0-9_-]{0,31}$/;
export const IDENTIFIER = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
export const SHA256 = /^[0-9a-f]{64}$/;
export const KID = /^[0-9a-f]{32}$/;
