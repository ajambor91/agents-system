/** The registers over a real Redis (TEST_REDIS_URL), and in memory. */

import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { join } from "node:path";
import { test } from "node:test";
import { setTimeout as wait } from "node:timers/promises";
import type { Content, Note } from "shared-memory";
import { Redis } from "shared-redis";
import { Forwarder } from "../../shared/lib/service/tests/forwarder.ts";
import { entryOf, fieldOf, type GroupKind } from "../src/entry.ts";
import { RedisRegisters } from "../src/redis-registers.ts";
import type { Registers } from "../src/registers.ts";
import { Words } from "../src/words.ts";
import { MemoryRegisters } from "./memory-registers.ts";

const url = process.env.TEST_REDIS_URL;
const words = new Words(join(import.meta.dirname, "../words"));
const EMPTY = { last: 0, messageId: "", notes: 0, length: 0, skipped: 0 };
const ALL = { groups: [], since: 0, until: Number.MAX_SAFE_INTEGER };

function entry(id: number, changes: Partial<Content> = {}) {
  const content: Content = { domain: "journal", title: "Zegar stanął", text: "Pękła sprężyna zegara.", people: [], topics: [], fields: [], corrects: [], replaces: [], disputes: [], closes: [], ...changes };
  const note: Note = { id, messageId: `m-${id}`, at: 100 + id, content, seal: { kid: "k", payload: "", signature: "" } };
  return entryOf(note, words);
}

async function contract(registers: Registers, mimir: string, hugin: string): Promise<void> {
  assert.deepEqual(await registers.progress(mimir), EMPTY);
  assert.deepEqual([await registers.ids(mimir, ALL), await registers.hidden(mimir), await registers.heads(mimir, [1]), await registers.groups(mimir, "topic"), await registers.pointingTo(mimir, 1)],
    [[], new Set(), [], [], []]);
  assert.deepEqual(await registers.postings(mimir, ["zegar", "x"]), [[], []]);

  const entries = [
    entry(1, { people: ["Hugin", "Ran: córka"], topics: ["zegar"], fields: [{ name: "stan", value: "Zbadane: w=2/3" }] }), entry(2, { domain: "habits", replaces: [1], text: "Zob. #note:1", topics: ["Zegar", "x y"] }),
    entry(4, { corrects: [1, 2], closes: [2], people: ["hugin"], text: "#note:1 #note:2 #note:1 #letter:hugin:7" }),
  ];
  await registers.enter(mimir, entries[0]!);
  await registers.enter(mimir, entries[1]!);
  await registers.skip(mimir, 3, "m-3");
  await registers.enter(mimir, entries[2]!);
  const before = await registers.progress(mimir);
  assert.deepEqual({ ...before, length: 0 }, { last: 4, messageId: "m-4", notes: 3, length: 0, skipped: 1 });
  assert.equal(before.length, entries.reduce((sum, one) => sum + one.words.values().next().value!.length, 0));
  // What has been there already changes nothing, and neither does what comes too late.
  for (const again of [entries[2]!, entry(3), entry(1, { topics: ["inny"] })]) await registers.enter(mimir, again);
  await registers.skip(mimir, 4, "inna");
  assert.deepEqual(await registers.progress(mimir), before);

  assert.deepEqual(await registers.ids(mimir, ALL), [4, 2, 1]);
  assert.deepEqual(await registers.ids(mimir, { ...ALL, since: 102, until: 102 }), [2]);
  const within = (...groups: ([GroupKind, string])[]) => registers.ids(mimir, { ...ALL, groups: groups.map(([kind, key]) => ({ kind, key })) });
  assert.deepEqual(await within(["person", "hugin"]), [4, 1]);
  assert.deepEqual(await within(["domain", "journal"], ["topic", "zegar"]), [1]);
  assert.deepEqual(await within(["person", "ran: córka"]), [1]);
  assert.deepEqual(await within(["topic", "nic"]), []);
  assert.deepEqual(await within(["field", "journal/stan=zbadane: w=2/3"], ["domain", "journal"]), [1]);
  assert.deepEqual(await registers.groups(mimir, "field"), [{ key: "journal/stan=zbadane: w=2/3", name: "Zbadane: w=2/3", notes: 1 }]);
  assert.deepEqual(fieldOf("journal/stan=zbadane: w=2/3"), { domain: "journal", field: "stan" });
  assert.deepEqual(await registers.ids(mimir, { groups: [{ kind: "person", key: "hugin" }], since: 102, until: 200 }), [4]);
  assert.deepEqual(await registers.hidden(mimir), new Set([1, 2]));
  const heads = await registers.heads(mimir, [2, 9, 1]);
  assert.deepEqual(heads, [{ ...entries[1]!.head, later: [{ relation: "corrects", by: 4 }, { relation: "closes", by: 4 }] },
    { ...entries[0]!.head, later: [{ relation: "replaces", by: 2 }, { relation: "corrects", by: 4 }] }]);
  assert.deepEqual(heads[0]!.links, { notes: [1], letters: [] });
  assert.deepEqual(await registers.pointingTo(mimir, 1), [4, 2]);
  const byName = (await registers.groups(mimir, "person")).sort((one, other) => one.notes - other.notes);
  assert.deepEqual(byName, [{ key: "ran: córka", name: "Ran: córka", notes: 1 }, { key: "hugin", name: "hugin", notes: 2 }], "as it was typed last");

  const [clock, spring, unknown] = await registers.postings(mimir, ["zegar", "sprezyna", "nic"]);
  assert.deepEqual(clock!.sort((one, other) => one.id - other.id)[0], { id: 1, ...entries[0]!.words.get("zegar")! });
  assert.deepEqual(spring, [{ id: 1, times: 1, from: 6, length: before.length - entries[1]!.words.get("zob")!.length - entries[2]!.words.get("note")!.length }]);
  assert.deepEqual(unknown, []);

  // Another account, whose name begins alike, has lists of its own.
  await registers.enter(hugin, entry(1));
  assert.deepEqual(await registers.ids(hugin, ALL), [1]);
  await registers.forget(mimir);
  assert.deepEqual([await registers.progress(mimir), await registers.ids(mimir, ALL), await registers.postings(mimir, ["zegar"])], [EMPTY, [], [[]]]);
  assert.deepEqual(await registers.ids(hugin, ALL), [1]);
  await registers.forget(hugin);
}

test("registers in memory keep the contract", () => contract(new MemoryRegisters(), "mimir", "mimir2"));

test("registers in Redis keep the contract", { skip: url === undefined && "no TEST_REDIS_URL" }, async (context) => {
  context.mock.method(console, "error", () => undefined);
  const address = new URL(url!);
  const door = new Forwarder(address);
  await door.open();
  address.host = `127.0.0.1:${door.port}`;
  const redis = new Redis(address.href, { silent: { code: "SILENT", message: "cisza" }, full: "pełno" });
  context.after(() => Promise.all([redis.close(), door.shut()]));
  const isAnswering = async () => { for (let time = 0; time < 100 && !redis.isAnswering; time += 1) await wait(50); };
  await isAnswering();
  // Accounts of this run only, for the server may be shared.
  const account = `m${randomBytes(4).toString("hex")}`;
  const registers = new RedisRegisters(redis);
  await contract(registers, account, `${account}2`);
  assert.deepEqual(await redis.client.keys(`metrica:v1:${account}*`), [], "nothing is left behind");

  // The answer is lost when the note is already entered: brought again, it still counts once.
  door.loseAnswerTo = "HINCRBY";
  await assert.rejects(registers.enter(account, entry(1)), { code: "SILENT" });
  door.loseAnswerTo = undefined;
  await isAnswering();
  await registers.enter(account, entry(1));
  assert.deepEqual(await registers.groups(account, "domain"), [{ key: "journal", name: "journal", notes: 1 }]);
  assert.equal((await registers.progress(account)).notes, 1);
  await registers.forget(account);
});
