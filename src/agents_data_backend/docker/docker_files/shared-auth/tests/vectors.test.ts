/** The shared cases of src/lib/authorization/resources/vectors.json; the Python library runs the same file. */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  checkDelivery, ConfigurationInvalid, decide, HardBarrier, KeyRegistry, MemoryReplayGuard, openSeal, parseBan, parseBasicRight,
  PublicKey, Refused, sha256Hex,
} from "../src/index.ts";

const vectors = JSON.parse(readFileSync(new URL("../../../../../lib/authorization/resources/vectors.json", import.meta.url), "utf8"));

async function runCases(cases: any[], atLeast: number, judge: (value: any) => string | Promise<string>): Promise<void> {
  assert.ok(cases.length >= atLeast, `only ${cases.length} cases`);
  const wrong: string[] = [];
  for (const item of cases) {
    let outcome: string;
    try {
      outcome = await judge(item);
    } catch (error) {
      if (!(error instanceof Refused)) throw new Error(`${item.name}: ${error}`, { cause: error });
      outcome = error.code;
    }
    if (outcome !== item.expect) wrong.push(`${item.name}: expected ${item.expect}, got ${outcome}`);
  }
  assert.deepEqual(wrong, []);
}

test("seals", async () => {
  const keys = new KeyRegistry(vectors.keys);
  await runCases(vectors.seals, 70, (item) => {
    openSeal(item.type, item.sealed, keys, item.now);
    return "OK";
  });
});

test("configurations", async () => {
  const readers: Record<string, (value: unknown) => string> = {
    barrier: (value) => (new HardBarrier(value).enabled ? "ON" : "OFF"),
    basic_right: (value) => (parseBasicRight(value), "OK"),
    ban: (value) => (parseBan(value), "OK"),
    key: (value) => (new PublicKey(value), "OK"),
  };
  await runCases(vectors.configurations, 30, (item) => {
    try {
      return readers[item.kind]!(item.value);
    } catch (error) {
      if (error instanceof ConfigurationInvalid) return "INVALID";
      throw error;
    }
  });
});

test("decisions", async () => {
  await runCases(vectors.decisions, 35, (item) => {
    const rules = {
      barrier: new HardBarrier(item.barrier), basicRights: item.basicRights.map(parseBasicRight), bans: item.bans.map(parseBan),
    };
    const decision = decide(item.question, rules, item.authorizations);
    assert.deepEqual([decision.grantId, decision.reservationRequired], [item.grantId, item.reservationRequired], item.name);
    return decision.source;
  });
});

test("deliveries", async () => {
  const guard = new MemoryReplayGuard(vectors.startedAt);
  await runCases(vectors.deliveries, 8, async (item) => {
    checkDelivery(item.document, item.aud, sha256Hex(item.body));
    await guard.claim(item.document, item.now);
    return "OK";
  });
});
