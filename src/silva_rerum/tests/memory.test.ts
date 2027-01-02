/** The memory behind the gate, over real HTTP: whose it is, what is signed, and what becomes of a note. */

import assert from "node:assert/strict";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { after, before, test } from "node:test";
import { Gate, sha256Hex } from "shared-auth";
import { createService } from "shared-service";
import { OfficeFixture, TestKey } from "../../shared/lib/auth/tests/office-fixture.ts";
import { operations, schema } from "../src/api.ts";
import { MemoryNotes } from "./memory-notes.ts";

const office = new OfficeFixture();
for (const name of ["munin", "sindri", "brokkr", "ran"]) office.agents.set(name, new TestKey());
office.writeKeys();
const notes = new MemoryNotes();
let server: Server;
let url: string;
let lastNumber = 0;

before(async () => {
  console.warn = () => undefined;
  const gate = new Gate("silva_rerum", office.files, office.clock);
  const app = createService({ gate, schema, operations: operations(notes, gate, office.clock), health: () => ({}) });
  await new Promise<void>((resolve) => void (server = app.listen(0, "127.0.0.1", resolve)));
  url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
after(() => (server.close(), office.remove()));

async function send(account: string, action: string, query: string, variables: object = {}, resource = `data/memory/agent/${account}`) {
  const body = JSON.stringify({ query, variables });
  const headers = { "x-agents-seal": office.request(account, "silva_rerum", action, resource, body) };
  const { data, errors } = await (await fetch(`${url}/graphql`, { method: "POST", headers, body })).json() as any;
  return errors === undefined ? Object.values(data)[0] as any : errors[0].extensions.code;
}

const PLAIN = { domain: "journal", title: "Zegar stanął", text: "Sprężyna pękła.", corrects: [], replaces: [], disputes: [], closes: [] };
const turn = (account: string) => send(account, "read", "{ nextNote { id at } }");
const memory = (account: string) => send(account, "read", "{ memory { domains { name purpose notes } missing } }");
const note = (account: string, id: number) =>
  send(account, "read", "query($id: Int!) { note(id: $id) { id at domain title text corrects replaces disputes closes later { relation by } flaw } }", { id });
const list = (account: string, flags: object = {}) =>
  send(account, "read", "query($domain: String, $withHidden: Boolean!, $before: Int, $first: Int! = 50) { notes(domain: $domain, withHidden: $withHidden, before: $before, first: $first) { items { id title later { relation by } } next } }",
    { withHidden: false, ...flags });
const ids = async (account: string, flags: object = {}) => (await list(account, flags)).items.map(({ id }: { id: number }) => id);

/** recordChanges: what the signature says otherwise than the note; changes: what the note says. */
async function remember(account: string, changes: object = {}, { number = `m-${lastNumber += 1}`, recordChanges = {}, key = office.agents.get(account)! } = {}) {
  const { id, at } = await turn(account);
  const content = { ...PLAIN, ...changes };
  const seal = key.seal("record", {
    subject: account, resource: `data/memory/agent/${account}`, recordId: number, kind: "note", seq: id, createdAt: at,
    bodySha256: sha256Hex(Buffer.from(JSON.stringify(content))), ...recordChanges,
  });
  return send(account, "append", `mutation($domain: String!, $title: String!, $text: String!, $corrects: [Int!]!, $replaces: [Int!]!, $disputes: [Int!]!, $closes: [Int!]!, $number: ID!, $seal: Seal!) {
    remember(domain: $domain, title: $title, text: $text, corrects: $corrects, replaces: $replaces, disputes: $disputes, closes: $closes, clientMessageId: $number, seal: $seal) { id at domain title later { relation by } }
  }`, { ...content, number, seal });
}

test("a note is kept as it was signed, and only its author finds it", async () => {
  assert.deepEqual(await turn("mimir"), { id: 1, at: office.now });
  const text = "Ząb „pękł”,\n\tżółw \\ \"cudzysłów\" \u2028 🕰 \u0001\u007f";
  assert.deepEqual(await remember("mimir", { text }), { id: 1, at: office.now, domain: "journal", title: PLAIN.title, later: [] });
  assert.deepEqual(await note("mimir", 1), { ...PLAIN, id: 1, at: office.now, text, later: [], flaw: null });

  assert.equal(await note("hugin", 1), "NOT_FOUND");
  assert.deepEqual(await ids("hugin"), []);
  assert.deepEqual(await turn("hugin"), { id: 1, at: office.now });
  assert.equal(await send("hugin", "read", "{ nextNote { id } }", {}, "data/memory/agent/mimir"), "BODY_MISMATCH");
});

test("even a right to another's memory opens nothing: no operation can name it", async () => {
  office.writeGrant("hugin", { resource: "data/memory/agent", scope: "subtree", actions: ["read", "append"] });
  assert.equal(await send("hugin", "read", "query { note(id: 1) { text } }", {}, "data/memory/agent/mimir"), "BODY_MISMATCH");
  assert.equal(await note("hugin", 1), "NOT_FOUND");
});

test("a signature for anything else than this note is refused, and nothing is written", async () => {
  const { id } = await turn("mimir");
  const wrong = [
    { bodySha256: sha256Hex(Buffer.from("co innego")) }, { resource: "data/memory/agent/hugin" }, { kind: "letter" }, { recordId: "inny" },
  ];
  for (const recordChanges of wrong) assert.equal(await remember("mimir", {}, { recordChanges }), "BODY_MISMATCH", JSON.stringify(recordChanges));
  assert.equal(await remember("mimir", {}, { recordChanges: { subject: "hugin" } }), "WRONG_SUBJECT");
  assert.equal(await remember("mimir", {}, { key: office.agents.get("hugin")!, recordChanges: { subject: "hugin" } }), "BODY_MISMATCH");
  assert.equal(await remember("mimir", {}, { key: new TestKey() }), "UNKNOWN_KEY");
  assert.equal(await remember("mimir", {}, { recordChanges: { extra: 1 } }), "MALFORMED_PAYLOAD");
  // The number comes in its turn, and the time is the service's own.
  for (const recordChanges of [{ seq: id + 1 }, { seq: 1 }, { createdAt: office.now - 61 }]) assert.equal(await remember("mimir", {}, { recordChanges }), "OUT_OF_TURN", JSON.stringify(recordChanges));
  assert.equal(await remember("mimir", {}, { recordChanges: { createdAt: office.now + 31 } }), "NOT_YET_VALID");
  assert.equal((await turn("mimir")).id, id);
});

test("a note sent again under its message number is still one note", async () => {
  const first = await remember("munin", {}, { number: "raz" });
  office.now += 5;
  assert.deepEqual(await remember("munin", {}, { number: "raz" }), first);
  for (const change of [{ text: "Co innego" }, { title: "Inny tytuł" }, { domain: "habits" }, { replaces: [1] }]) assert.equal(await remember("munin", change, { number: "raz" }), "CONFLICT");
  assert.deepEqual(await ids("munin"), [1]);
  assert.equal((await remember("munin", {}, { number: "dwa" })).id, 2);
});

test("only what its author replaced or closed leaves the list, and the note itself says so", async () => {
  await remember("sindri", { title: "Obiecałem młot", domain: "operations" });
  await remember("sindri", { title: "Ogień wymaga miecha" });
  await remember("sindri", { title: "Dwóch miechów", corrects: [2] });
  await remember("sindri", { title: "Młot oddany", domain: "operations", closes: [1] });
  await remember("sindri", { title: "Wątpię w miechy", disputes: [2, 3] });
  await remember("sindri", { title: "Jednego miecha", replaces: [3] });

  const shown = (await list("sindri")).items;
  assert.deepEqual(shown.map(({ id }: { id: number }) => id), [6, 5, 4, 2]);
  assert.deepEqual(shown.at(-1).later, [{ relation: "corrects", by: 3 }, { relation: "disputes", by: 5 }]);
  assert.deepEqual(await ids("sindri", { withHidden: true }), [6, 5, 4, 3, 2, 1]);
  assert.deepEqual(await ids("sindri", { domain: "operations" }), [4]);
  // Hidden is not gone: it is read with a warning.
  const closed = await note("sindri", 1);
  assert.deepEqual([closed.title, closed.later], ["Obiecałem młot", [{ relation: "closes", by: 4 }]]);
  assert.deepEqual((await note("sindri", 5)).disputes, [2, 3]);

  // A note speaks only about earlier ones.
  for (const number of [7, 8, 0, -1]) assert.equal(await remember("sindri", { closes: [number] }), "NOT_FOUND", String(number));
  assert.equal(await remember("sindri", { closes: [2, 2] }), "BAD_VALUE");
  assert.equal(await remember("sindri", { closes: Array.from({ length: 65 }, (_, number) => number + 1) }), "BAD_VALUE");
  assert.equal((await turn("sindri")).id, 7);
});

test("pages lead to each other past any number of hidden notes", async () => {
  // Far more than one look into the database takes; put there directly, for a list reads no signatures.
  let id = 0;
  const write = (changes: object) => notes.add("brokkr", { id: id += 1, messageId: `b-${id}`, at: office.now, content: { ...PLAIN, ...changes }, seal: { kid: "", payload: "", signature: "" } });
  await write({});
  for (let count = 0; count < 10; count += 1) {
    const old = Array.from({ length: 50 }, (_, number) => id + number + 1);
    for (const _ of old) await write({});
    await write({ replaces: old });
  }
  const last = (await turn("brokkr")).id - 1;
  const tidy = Array.from({ length: 10 }, (_, count) => last - 51 * count);
  assert.deepEqual(await ids("brokkr"), [...tidy, 1]);

  const walked: number[][] = [];
  for (let before: number | null | undefined; before !== null; ) {
    const page: { items: { id: number }[]; next: number | null } = await list("brokkr", { first: 4, before });
    walked.push(page.items.map(({ id }) => id));
    before = page.next;
  }
  assert.deepEqual(walked, [tidy.slice(0, 4), tidy.slice(4, 8), [...tidy.slice(8), 1]]);
  // A full last page does not promise another one.
  assert.equal((await list("brokkr", { first: 11 })).next, null);
  for (const first of [0, -1, 101]) assert.equal(await list("brokkr", { first }), "BAD_VALUE");
});

test("a note has a domain of its author's own, a title of one line and a reasonable size", async () => {
  for (const domain of ["machiny", "codex", "sources", "rooms", "", "constructor"]) assert.equal(await remember("mimir", { domain }), "BAD_VALUE", domain);
  assert.equal(await list("mimir", { domain: "machiny" }), "BAD_VALUE");
  for (const title of ["", " ", " x", "x ", "a\nb", "a\u2028b", "a\u001bb", "x".repeat(161)]) assert.equal(await remember("mimir", { title }), "BAD_VALUE", JSON.stringify(title));
  for (const text of ["", " \n", "x".repeat(100_001)]) assert.equal(await remember("mimir", { text }), "BAD_VALUE");
  for (const number of ["", "a:b", "x".repeat(65)]) assert.equal(await remember("mimir", {}, { number, recordChanges: { recordId: "x" } }), "BAD_VALUE");
  assert.equal((await remember("mimir", { title: "x".repeat(160), text: "x".repeat(100_000) })).title.length, 160);
});

test("a list carries no texts", async () => {
  assert.equal(await send("mimir", "read", "{ notes(withHidden: false) { items { text } } }"), "BAD_REQUEST");
});

test("the memory says how much it holds, and that something was taken from it or changed", async () => {
  for (const domain of ["habits", "journal", "journal", "people"]) await remember("ran", { domain });
  const counted = async () => (await memory("ran")).domains.map(({ name, notes: many }: { name: string; notes: number }) => [name, many]);
  assert.deepEqual(await counted(), [["operations", 0], ["habits", 1], ["people", 1], ["journal", 2], ["workshop", 0]]);
  assert.equal((await memory("ran")).missing, 0);
  assert.equal((await memory("sindri")).missing, 0);

  notes.tamper("ran", (kept) => kept.filter(({ id }) => id !== 2));
  assert.equal((await memory("ran")).missing, 1);
  for (const change of [{ content: { ...PLAIN, text: "podmiana" } }, { at: 5 }, { messageId: "inny" }]) {
    let before: any;
    notes.tamper("ran", (kept) => kept.map((one) => one.id === 3 ? (before = one, { ...one, ...change }) : one));
    assert.equal((await note("ran", 3)).flaw, "BODY_MISMATCH");
    notes.tamper("ran", (kept) => kept.map((one) => one.id === 3 ? before : one));
  }
  assert.equal((await note("ran", 3)).flaw, null);
});

test("a note outlives an ordinary change of the key, but not its theft", async () => {
  await remember("munin", { title: "Przed zmianą" }, { number: "klucz" });
  const { id } = (await list("munin")).items[0];
  const old = office.agents.get("munin")!;
  office.agents.set("munin", new TestKey());
  for (const [state, flaw] of [["retiring", null], ["revoked", "KEY_REVOKED"]] as const) {
    office.extraKeys = [old.entry("agent", "munin", state)];
    office.writeKeys();
    const read = await note("munin", id);
    assert.deepEqual([read.title, read.flaw], ["Przed zmianą", flaw]);
  }
});

test("a ban on the memory holds here as well", async () => {
  office.writeBans([{ banId: "b-1", subject: "mimir", actions: ["append"], resource: "data/memory", reason: "cisza" }]);
  assert.equal(await remember("mimir"), "BANNED");
  assert.equal((await note("mimir", 1)).id, 1);
  office.writeBans([]);
});
