/** An agent's application for a right. What was asked never changes; a different wish is a new application. */

import { fromBase64, type KeyRegistry } from "shared-auth";
import type { SigningKey } from "./signing-key.ts";

export type ApplicationState = "OPEN" | "APPROVED" | "REJECTED" | "COLLECTED" | "EXPIRED";

export interface Application {
  readonly id: string;
  readonly account: string;
  readonly actions: string[];
  readonly resource: string;
  readonly scope: "exact" | "subtree";
  readonly days: number;
  /** The agent's own words, never a fact the office established. */
  readonly reason: string;
  readonly createdAt: number;
  readonly state: ApplicationState;
  /** An open application waits for a decision, an approved one for its owner. */
  readonly expiresAt: number;
  readonly decidedAt: number | null;
  readonly note: string | null;
  /** Bans the human saw and decided to lift. */
  readonly lifts: string[];
  readonly grantId: string | null;
}

/** As it lies in the database: whoever writes there past the office cannot approve anything. */
export interface SignedApplication extends Application {
  readonly kid: string;
  readonly signature: string;
}

const DOMAIN = "agents-system:application:v1\n";

/** The state now: a deadline passes without anybody writing it down. */
export function stateOf(application: Application, now: number): ApplicationState {
  const waits = application.state === "OPEN" || application.state === "APPROVED";
  return waits && now >= application.expiresAt ? "EXPIRED" : application.state;
}

export function signApplication(application: Application, key: SigningKey): SignedApplication {
  return { ...application, kid: key.kid, signature: key.sign(textOf(application)) };
}

export function isGenuine(application: SignedApplication, keys: KeyRegistry): boolean {
  const key = keys.get(application.kid);
  const signature = fromBase64(application.signature);
  return key?.role === "office" && key.state !== "revoked" && signature?.length === 64 && key.verifies(signature, textOf(application));
}

function textOf(item: Application): Uint8Array {
  return Buffer.from(DOMAIN + JSON.stringify([
    item.id, item.account, item.actions, item.resource, item.scope, item.days, item.reason, item.createdAt, item.state, item.expiresAt,
    item.decidedAt, item.note, item.lifts, item.grantId,
  ]));
}
