/** One service's gate: who sent this request, and may they do what the service is about to do. */

import { SEGMENT } from "./consts.ts";
import { decide, type Decision, type Rules } from "./decision.ts";
import { checkDelivery, MemoryReplayGuard, type ReplayGuard } from "./delivery.ts";
import type { RecordDocument, RequestDocument } from "./documents.ts";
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

  /** Every account that has a key now. */
  accounts(): string[] {
    return this.#files.keys().activeOwners("agent");
  }

  /** Keys by which nothing is proved any more, as after a theft. */
  revokedKeys(): ReadonlySet<string> {
    return this.#files.keys().revoked();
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
    return new Caller(document, key.kid, (caller) => this.#judge(caller), (caller) => this.#rightsOf(caller));
  }

  /** What an agent signed to last, such as a note, or Refused. Whether it is about the thing at hand is for the service to compare. */
  openRecord(sealed: unknown): RecordDocument {
    return openSeal("record", sealed, this.#files.keys(), this.#clock()).document;
  }

  async #judge({ document, kid }: Caller): Promise<string | null> {
    const { action, resource, bodySha256 } = document;
    const decision = this.#decider(document.subject, kid)(action, resource, bodySha256);
    if (decision.reservationRequired) throw new Refused("RESERVATION_REQUIRED", "This right has a limit of uses, which this service cannot reserve");
    await this.#replays.claim(document, this.#clock());
    return decision.grantId;
  }

  #rightsOf({ subject, kid }: Caller): Rights {
    const ask = this.#decider(subject, kid);
    return (action, resource) => {
      try {
        // Without a body: a right to one exact text is not a right to look around.
        return !ask(action, resource, null).reservationRequired;
      } catch (error) {
        if (error instanceof Refused) return false;
        throw error;
      }
    };
  }

  /** Judges by the files as they are now; they are read once, however many questions follow. */
  #decider(subject: string, subjectKid: string): (action: string, resource: string, bodySha256: string | null) => Decision {
    // The office writes bans before rights, so they are read after them: no new right is seen without the newest bans.
    const { valid } = this.#files.grants(subject, this.#files.keys(), this.#clock());
    const rules = { ...this.#rules, bans: this.#files.bans() };
    return (action, resource, bodySha256) => decide({ subject, action, resource, subjectKid, bodySha256 }, rules, valid);
  }
}

type Rights = (action: string, resource: string) => boolean;

export class Caller {
  readonly document: RequestDocument;
  readonly kid: string;
  readonly #judge: (caller: Caller) => Promise<string | null>;
  readonly #readRights: (caller: Caller) => Rights;
  #rights: Rights | undefined;

  constructor(document: RequestDocument, kid: string, judge: (caller: Caller) => Promise<string | null>, readRights: (caller: Caller) => Rights) {
    this.document = document;
    this.kid = kid;
    this.#judge = judge;
    this.#readRights = readRights;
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

  /**
   * Whether this caller has such a right as well. For what a deed meets on its way, such as
   * the threads of a list; it never stands in for authorize, and it uses nothing up.
   */
  may(action: string, resource: string): boolean {
    this.#rights ??= this.#readRights(this);
    return this.#rights(action, resource);
  }
}
