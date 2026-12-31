/**
 * The hard barrier of the server's configuration. It only forbids and nothing lifts it.
 *
 * Kept apart from keys and seals: a fault there must not switch this off.
 */

import { ACTIONS, ANY_ACTION } from "./consts.ts";
import { ConfigurationInvalid } from "./errors.ts";
import { isResource, isWithin } from "./resources.ts";
import { hasExactly, isObject, isOneOf, isText } from "./values.ts";

export interface BarrierRule {
  readonly resource: string;
  readonly actions: ReadonlySet<string>;
  readonly who: "everyone" | "not_owner";
  readonly reason: string;
}

export function actionsOf(value: unknown, where: string): ReadonlySet<string> {
  if (!Array.isArray(value) || value.length === 0 || !value.every((action) => isOneOf([...ACTIONS, ANY_ACTION], action))) {
    throw new ConfigurationInvalid(`${where}: wrong actions`);
  }
  return new Set(value.includes(ANY_ACTION) ? ACTIONS : value);
}

export class HardBarrier {
  readonly enabled: boolean = false;
  readonly rules: readonly BarrierRule[] = [];

  /** Throws ConfigurationInvalid: the service must not start with a barrier it does not understand. */
  constructor(configuration: unknown) {
    if (configuration === null || configuration === undefined) return;
    if (!isObject(configuration) || Object.keys(configuration).some((name) => name !== "enabled" && name !== "rules")) {
      throw new ConfigurationInvalid("hard_barrier: only enabled and rules");
    }
    if (typeof configuration.enabled !== "boolean") throw new ConfigurationInvalid("hard_barrier.enabled must be true or false");
    const rules = Object.hasOwn(configuration, "rules") ? configuration.rules : [];
    if (!Array.isArray(rules)) throw new ConfigurationInvalid("hard_barrier.rules must be a list");
    // Rules of a disabled barrier are checked too: a typo should show before the day it is needed.
    const parsed = rules.map((rule, index) => parseRule(rule, index + 1));
    if (!configuration.enabled) return;
    if (parsed.length === 0) throw new ConfigurationInvalid("hard_barrier is enabled without rules");
    this.enabled = true;
    this.rules = parsed;
  }

  forbiddingRule(subject: string, action: string, resource: string): BarrierRule | undefined {
    return this.rules.find((rule) => forbids(rule, subject, action, resource));
  }
}

function forbids(rule: BarrierRule, subject: string, action: string, resource: string): boolean {
  if (!rule.actions.has(action) || !isWithin(resource, rule.resource)) return false;
  if (rule.who === "everyone") return true;
  return resource.slice(rule.resource.length + 1).split("/")[0] !== subject;
}

function parseRule(rule: unknown, number: number): BarrierRule {
  const where = `hard_barrier rule ${number}`;
  if (!hasExactly(rule, ["resource", "actions", "who", "reason"])) {
    throw new ConfigurationInvalid(`${where}: needs exactly resource, actions, who, reason`);
  }
  if (!isResource(rule.resource)) throw new ConfigurationInvalid(`${where}: wrong resource`);
  if (rule.who !== "everyone" && rule.who !== "not_owner") throw new ConfigurationInvalid(`${where}: who must be everyone or not_owner`);
  if (!isText(rule.reason)) throw new ConfigurationInvalid(`${where}: needs a reason`);
  return { resource: rule.resource, actions: actionsOf(rule.actions, where), who: rule.who, reason: rule.reason };
}
