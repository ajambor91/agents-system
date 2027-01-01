import type { AttestationDocument, RequestDocument } from "./documents.ts";
import { Refused } from "./errors.ts";

/**
 * Was this request meant for this service and does it carry this content?
 * bodySha256 is computed by the receiver from what arrived.
 */
export function checkDelivery(document: RequestDocument | AttestationDocument, aud: string, bodySha256: string): void {
  if (document.aud !== aud) throw new Refused("WRONG_AUDIENCE");
  if (document.bodySha256 !== bodySha256) throw new Refused("BODY_MISMATCH");
}

/** Each operationId counts once per subject until the request expires. */
export interface ReplayGuard {
  /** Refused REPLAYED when the number was already used, and EXPIRED when the request ran out after it had been opened. */
  claim(document: RequestDocument | AttestationDocument, now: number): Promise<void>;
}

/** The numbers are lost with the process, so requests issued before it started are refused. */
export class MemoryReplayGuard implements ReplayGuard {
  readonly #startedAt: number;
  readonly #used = new Map<string, number>();

  constructor(startedAt: number) {
    this.#startedAt = startedAt;
  }

  async claim(document: RequestDocument | AttestationDocument, now: number): Promise<void> {
    // At this very second its number is forgotten, so a second use would pass for the first one.
    if (document.exp <= now) throw new Refused("EXPIRED");
    for (const [number, expires] of this.#used) if (expires <= now) this.#used.delete(number);
    // A space appears in neither part, so two pairs never give the same text.
    const number = `${document.subject} ${document.operationId}`;
    if (this.#used.has(number) || document.iat < this.#startedAt) throw new Refused("REPLAYED");
    this.#used.set(number, document.exp);
  }
}
