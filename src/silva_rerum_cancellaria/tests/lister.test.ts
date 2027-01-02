/** How the notes reach the lists, whatever happens on the way. */

import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { setTimeout as wait } from "node:timers/promises";
import type { Note } from "shared-memory";
import { Lister, type Lists, type Progress } from "../src/lister.ts";
import { MemoryNotes } from "./memory-notes.ts";

class FakeLists implements Lists {
  readonly entered = new Map<string, Note[]>();
  readonly batches: number[] = [];
  isAway = false;
  delayMs = 0;

  async progress(account: string): Promise<Progress> {
    await this.#answer();
    const last = this.entered.get(account)?.at(-1);
    return { last: last?.id ?? 0, messageId: last?.messageId ?? "" };
  }

  async enter(account: string, notes: readonly Note[]): Promise<void> {
    await this.#answer();
    this.batches.push(notes.length);
    const before = this.entered.get(account) ?? [];
    this.entered.set(account, [...before, ...notes.filter(({ id }) => id > (before.at(-1)?.id ?? 0))]);
  }

  async forget(account: string): Promise<void> {
    await this.#answer();
    this.entered.delete(account);
  }

  ids(account: string): number[] {
    return (this.entered.get(account) ?? []).map(({ id }) => id);
  }

  async #answer(): Promise<void> {
    await wait(this.delayMs);
    if (this.isAway) throw new Error("away");
  }
}

let notes: MemoryNotes;
let lists: FakeLists;
let lister: Lister;
beforeEach((context) => {
  for (const method of ["warn", "error"] as const) (context as unknown as { mock: typeof import("node:test").mock }).mock.method(console, method, () => undefined);
  notes = new MemoryNotes();
  lists = new FakeLists();
  lister = new Lister(notes, lists);
});

async function write(count: number, { from = 1, text = "x", message = "m" } = {}): Promise<void> {
  for (let id = from; id < from + count; id += 1) {
    const content = { domain: "journal", title: "x", text, people: [], topics: [], fields: [], corrects: [], replaces: [], disputes: [], closes: [] };
    await notes.add("mimir", { id, messageId: `${message}-${id}`, at: 1, content, seal: { kid: "", payload: "", signature: "" } });
  }
}
const upTo = (last: number) => Array.from({ length: last }, (_, index) => index + 1);

test("whatever is missing in the lists is brought, in parts of a reasonable size", async () => {
  await write(250);
  assert.equal(await lister.list("mimir"), true);
  assert.deepEqual(lists.ids("mimir"), upTo(250));
  assert.deepEqual(lists.batches, [100, 100, 50]);
  await write(12, { from: 251, text: "x".repeat(100_000) });
  assert.equal(await lister.list("mimir"), true);
  assert.deepEqual(lists.ids("mimir"), upTo(262));
  assert.ok(Math.max(...lists.batches.slice(3)) <= 6, String(lists.batches));
  assert.equal(await lister.list("hugin"), true);
});

test("many notes at once share the way, and each is there when its author hears so", async () => {
  lists.delayMs = 5;
  const answers = await Promise.all(upTo(40).map(async (id) => {
    await write(1, { from: id });
    return [await lister.list("mimir"), lists.ids("mimir").includes(id)];
  }));
  assert.ok(answers.every(([isListed, isThere]) => isListed && isThere));
  assert.ok(lists.batches.length < 10, String(lists.batches));
});

test("without the lists nobody waits, and later everything is there", async () => {
  await write(1);
  lists.isAway = true;
  assert.equal(await lister.list("mimir"), false);
  lists.isAway = false;
  lists.delayMs = 50;
  const start = performance.now();
  assert.equal(await lister.list("mimir"), false, "not asked again so soon");
  assert.ok(performance.now() - start < 20);
  await lister.catchUp(() => ["hugin", "mimir"]);
  assert.deepEqual(lists.ids("mimir"), [1]);
  assert.equal(await lister.list("mimir"), true);

  // Lists that have frozen keep an author for a moment only.
  lists.delayMs = 1500;
  await write(1, { from: 2 });
  const frozen = performance.now();
  assert.equal(await lister.list("mimir"), false);
  assert.ok(performance.now() - frozen < 900);
});

test("accounts that cannot be read now are read the next time", async () => {
  await write(1);
  await assert.doesNotReject(lister.catchUp(() => { throw new Error("keys.json is being replaced"); }));
  await lister.catchUp(() => ["mimir"]);
  assert.deepEqual(lists.ids("mimir"), [1]);
});

test("trouble with one memory does not keep the others away", async () => {
  await write(1);
  await notes.add("hugin", { ...(await notes.find("mimir", 1))! });
  const enter = lists.enter.bind(lists);
  lists.enter = async (account, sent) => account === "mimir" ? Promise.reject(new Error("poison")) : enter(account, sent);
  await lister.catchUp(() => ["mimir", "hugin"]);
  assert.deepEqual([lists.ids("mimir"), lists.ids("hugin")], [[], [1]]);
  assert.equal(await lister.list("hugin"), true);
});

test("lists of a memory that went back to an older state are made anew", async () => {
  await write(5);
  await lister.list("mimir");
  // A restored backup: the newest notes are gone, and then another one takes a number that the lists know already.
  notes.tamper("mimir", (kept) => kept.slice(0, 3));
  await lister.catchUp(() => ["mimir"]);
  assert.deepEqual(lists.ids("mimir"), [1, 2, 3]);
  notes.tamper("mimir", (kept) => kept.slice(0, 2));
  await write(1, { from: 3, message: "inna" });
  await lister.catchUp(() => ["mimir"]);
  assert.deepEqual(lists.entered.get("mimir")!.map(({ messageId }) => messageId), ["m-1", "m-2", "inna-3"]);
});
