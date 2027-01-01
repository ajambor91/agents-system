/** Seals, keys, the hard barrier, the decision and the gate of AUTHORIZATION_CONTRACT.md. */

export { HardBarrier, type BarrierRule } from "./barrier.ts";
export type { DocumentType, KeyState, Role } from "./consts.ts";
export {
  decide, parseBan, parseBasicRight, type Ban, type BasicRight, type Decision, type Question, type Rules,
} from "./decision.ts";
export { checkDelivery, MemoryReplayGuard, type ReplayGuard } from "./delivery.ts";
export { checkDocument } from "./documents.ts";
export type {
  AttestationDocument, AuthorizationDocument, Documents, RecordDocument, RequestDocument,
} from "./documents.ts";
export { fromBase64, sha256Hex, toBase64 } from "./encoding.ts";
export { ConfigurationInvalid, Refused } from "./errors.ts";
export { Caller, Gate, systemClock, type Clock } from "./gate.ts";
export { KeyRegistry, kidOf, PublicKey } from "./keys.ts";
export { OfficeFiles, type Grants, type OfficeDirectories } from "./office-files.ts";
export { isResource, isWithin } from "./resources.ts";
export { isPlace, MAX_PURPOSE, MAX_RETENTION_HOURS, parseRoom, type Room } from "./rooms.ts";
export { openSeal, type Opened } from "./seal.ts";
