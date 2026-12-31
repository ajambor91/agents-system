/** One service's gate: who sent this request, and may they do what the service is about to do. */

import { SEGMENT } from "./consts.ts";
import { decide, type Rules } from "./decision.ts";
import { checkDelivery, MemoryReplayGuard, type ReplayGuard } from "./delivery.ts";
import type { RequestDocument } from "./documents.ts";
import { sha256Hex } from "./encoding.ts";
import { ConfigurationInvalid, Refused } from "./errors.ts";
import type { OfficeFiles } from "./office-files.ts";
import { openSeal } from "./seal.ts";

export type Clock = () => number;
export const systemClock: Clock = () => Math.floor(Date.now() / 1000);

export class Gate {
  readonly service: string;
  /** false: the service works, but says so. */
  readonly hasHardBarrier: boolean;
  readonly #files: OfficeFiles;
  readonly #rules: Omit<Rules, "bans">;
  readonly #clock: Clock;
  readonly #replays: ReplayGuard;

  /** Throws ConfigurationInvalid: a service must not start with rules it does not understand. */
  constructor(service: string, files: OfficeFiles, clock: Clock = systemClock) {
    if (!SEGMENT.test(service)) throw new ConfigurationInvalid(`Wrong name of a service: ${service}`);
    this.service = service;
    this.#files = files;
    this.#rules = files.rules();
    files.keys();
    files.bans();
    this.#clock = clock;
    this.#replays = new MemoryReplayGuard(clock());
    this.hasHardBarrier = this.#rules.barrier.enabled;
  }

  /** Whether this account has a key, so that somebody may answer for it. */
  knows(account: string): boolean {
    return this.#files.keys().activeKeyOf("agent", account) !== undefined;
  }

  /** The caller whose key sealed this very body for this service, or Refused. Gives no right yet. */
  open(seal: string | undefined, body: Uint8Array): Caller {
    let sealed: unknown;
    try {
      sealed = JSON.parse(seal ?? "");
    } catch {
      throw new Refused("MALFORMED_SEAL", "The request carries no seal");
    }
    const { document, key } = openSeal("request", sealed, this.#files.keys(), this.#clock());
    checkDelivery(document, this.service, sha256Hex(body));
    return new Caller(document, key.kid, (caller) => this.#judge(caller));
  }

  async #judge({ document, kid }: Caller): Promise<string | null> {
    const now = this.#clock();
    const { subject, action, resource, bodySha256 } = document;
    const grants = this.#files.grants(subject, this.#files.keys(), now);
    const decision = decide({ subject, action, resource, subjectKid: kid, bodySha256 }, { ...this.#rules, bans: this.#files.bans() }, grants.valid);
    if (decision.reservationRequired) throw new Refused("RESERVATION_REQUIRED", "This right has a limit of uses, which this service cannot reserve");
    await this.#replays.claim(document, now);
    return decision.grantId;
  }
}

export class Caller {
  readonly document: RequestDocument;
  readonly kid: string;
  readonly #judge: (caller: Caller) => Promise<string | null>;

  constructor(document: RequestDocument, kid: string, judge: (caller: Caller) => Promise<string | null>) {
    this.document = document;
    this.kid = kid;
    this.#judge = judge;
  }

  get subject(): string {
    return this.document.subject;
  }

  /**
   * Call right before the deed, with the action and resource the service worked out itself.
   * One seal lets through one deed. Gives the number of the grant used, or null for a basic right.
   */
  async authorize(action: string, resource: string): Promise<string | null> {
    if (this.document.action !== action || this.document.resource !== resource) {
      throw new Refused("BODY_MISMATCH", `The seal names another deed than ${action} ${resource}`);
    }
    return this.#judge(this);
  }
}
