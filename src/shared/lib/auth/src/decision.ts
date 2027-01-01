/** Who may do what: barrier, authorization, ban, basic right, refusal (contract, chapter 5). */

import { actionsOf, type HardBarrier } from "./barrier.ts";
import { ANYONE, IDENTIFIER, SCOPES, SUBJECT, SUBJECT_PLACEHOLDER } from "./consts.ts";
import type { AuthorizationDocument } from "./documents.ts";
import { ConfigurationInvalid, Refused } from "./errors.ts";
import { covers, isResource, isWithin } from "./resources.ts";
import { hasExactly, isOneOf, isText, matches } from "./values.ts";

export interface BasicRight {
  readonly subject: string;
  readonly actions: ReadonlySet<string>;
  readonly scope: string;
  readonly resource: string;
}

/** Always covers the whole branch. */
export interface Ban {
  readonly banId: string;
  readonly subject: string;
  readonly actions: ReadonlySet<string>;
  readonly resource: string;
  readonly reason: string;
}

export interface Question {
  readonly subject: string;
  readonly action: string;
  readonly resource: string;
  /** Key that sealed the request. */
  readonly subjectKid: string | null;
  readonly bodySha256: string | null;
}

export interface Decision {
  readonly source: "authorization" | "basic_right";
  readonly grantId: string | null;
  /** The grant has a limit of uses: the service must reserve one in the office first. */
  readonly reservationRequired: boolean;
}

export interface Rules {
  readonly barrier: HardBarrier;
  readonly basicRights: readonly BasicRight[];
  readonly bans: readonly Ban[];
}

export function parseBasicRight(entry: unknown): BasicRight {
  if (!hasExactly(entry, ["subject", "actions", "scope", "resource"])) {
    throw new ConfigurationInvalid("A basic right needs exactly: subject, actions, scope, resource");
  }
  const subject = parseSubject(entry.subject, "basic right");
  if (typeof entry.resource !== "string" || !isResource(withSubject(entry.resource, "x"))) {
    throw new ConfigurationInvalid("Basic right: wrong resource");
  }
  if (!isOneOf(SCOPES, entry.scope)) throw new ConfigurationInvalid("Basic right: wrong scope");
  return { subject, actions: actionsOf(entry.actions, "basic right"), scope: entry.scope, resource: entry.resource };
}

export function parseBan(entry: unknown): Ban {
  if (!hasExactly(entry, ["banId", "subject", "actions", "resource", "reason"])) {
    throw new ConfigurationInvalid("A ban needs exactly: banId, subject, actions, resource, reason");
  }
  if (!matches(IDENTIFIER, entry.banId)) throw new ConfigurationInvalid("Ban: wrong banId");
  const subject = parseSubject(entry.subject, "ban");
  if (!isResource(entry.resource)) throw new ConfigurationInvalid("Ban: wrong resource");
  if (!isText(entry.reason)) throw new ConfigurationInvalid("Ban: needs a reason");
  return { banId: entry.banId, subject, actions: actionsOf(entry.actions, "ban"), resource: entry.resource, reason: entry.reason };
}

/**
 * The decision, or Refused with HARD_BARRIER, BANNED or NO_RIGHT.
 *
 * authorizations: documents already opened with openSeal, never ones the caller only sent.
 */
export function decide(question: Question, rules: Rules, authorizations: readonly AuthorizationDocument[] = []): Decision {
  const { subject, action, resource } = question;
  if (!isResource(resource)) throw new Refused("NO_RIGHT", "Not a resource");
  const rule = rules.barrier.forbiddingRule(subject, action, resource);
  if (rule !== undefined) throw new Refused("HARD_BARRIER", rule.reason);

  const standing = rules.bans.filter((ban) => concerns(ban, subject, action) && isWithin(resource, ban.resource));
  const fitting = authorizations.filter((grant) => fits(grant, question) && standing.every((ban) => grant.overrides.includes(ban.banId)));
  // A grant without a limit first, so that a limited one is not used up needlessly.
  const grant = fitting.find((item) => item.maxUses === null) ?? fitting[0];
  if (grant !== undefined) return { source: "authorization", grantId: grant.grantId, reservationRequired: grant.maxUses !== null };
  if (standing.length > 0) throw new Refused("BANNED", standing[0]!.reason);
  if (rules.basicRights.some((right) => concerns(right, subject, action) && covers(right.scope, withSubject(right.resource, subject), resource))) {
    return { source: "basic_right", grantId: null, reservationRequired: false };
  }
  throw new Refused("NO_RIGHT", `${subject} has no right to ${action} ${resource}`);
}

function concerns(rule: BasicRight | Ban, subject: string, action: string): boolean {
  return (rule.subject === ANYONE || rule.subject === subject) && rule.actions.has(action);
}

function fits(grant: AuthorizationDocument, question: Question): boolean {
  return grant.subject === question.subject && grant.subjectKid === question.subjectKid && grant.actions.includes(question.action)
    && covers(grant.scope, grant.resource, question.resource) && (grant.bodySha256 === null || grant.bodySha256 === question.bodySha256);
}

function withSubject(resource: string, subject: string): string {
  return resource.split("/").map((segment) => (segment === SUBJECT_PLACEHOLDER ? subject : segment)).join("/");
}

function parseSubject(value: unknown, where: string): string {
  if (value !== ANYONE && !matches(SUBJECT, value)) throw new ConfigurationInvalid(`${where}: wrong subject`);
  return value as string;
}
