/** The lists behind the gate and the side door, over real HTTP. */

import assert from "node:assert/strict";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { Gate, sha256Hex } from "shared-auth";
import type { Content, Note } from "shared-memory";
import { createService } from "shared-service";
import { OfficeFixture, TestKey } from "../../shared/lib/auth/tests/office-fixture.ts";
import { operations, schema } from "../src/api.ts";
import { createFeed } from "../src/feed.ts";
import { Words } from "../src/words.ts";
import { MemoryRegisters } from "./memory-registers.ts";

const SERVICE = "metrica_regni_cancellaria";
const office = new OfficeFixture();
for (const name of ["munin", "sindri", "ran"]) office.agents.set(name, new TestKey());
office.writeKeys();
const words = new Words(join(import.meta.dirname, "../words"));
const registers = new MemoryRegisters();
const servers: Server[] = [];
let url: string;
let door: string;

before(async () => {
  console.warn = () => undefined;
  const gate = new Gate(SERVICE, office.files, office.clock);
  const open = (app: { listen: Function }) => new Promise<string>((resolve) => {
    const server: Server = app.listen(0, "127.0.0.1", () => resolve(`http://127.0.0.1:${(server.address() as AddressInfo).port}`));
    servers.push(server);
  });
  url = await open(createService({ gate, schema, operations: operations(registers, words, gate), health: () => ({}) }));
  door = await open(createFeed(registers, words, gate, "haslo"));
});
after(() => (servers.forEach((server) => server.close()), office.remove()));

async function ask(account: string, query: string, variables: object = {}, resource = `data/memory/agent/${account}`) {
  const body = JSON.stringify({ query, variables });
  const headers = { "x-agents-seal": office.request(account, SERVICE, "read", resource, body) };
  const { data, errors } = await (await fetch(`${url}/graphql`, { method: "POST", headers, body })).json() as any;
  return errors === undefined ? Object.values(data)[0] as any : errors[0].extensions.code;
}

const HEAD = "{ id at domain title people topics later { relation by } flaw }";
const search = (account: string, asked: string, flags: object = {}) =>
  ask(account, `query($words: String!, $domain: String, $withHidden: Boolean!, $first: Int! = 10) { search(words: $words, domain: $domain, withHidden: $withHidden, first: $first) { items { note ${HEAD} score from } through } }`,
    { words: asked, withHidden: false, ...flags });
const found = async (account: string, asked: string, flags: object = {}) => (await search(account, asked, flags)).items.map(({ note }: any) => note.id);
const recall = (account: string, flags: object = {}) =>
  ask(account, `query($domain: String, $fields: [FieldValueInput!]! = [], $person: String, $topic: String, $since: Int, $until: Int, $withHidden: Boolean!, $before: Int, $first: Int! = 50) { recall(domain: $domain, fields: $fields, person: $person, topic: $topic, since: $since, until: $until, withHidden: $withHidden, before: $before, first: $first) { items ${HEAD} next through } }`,
    { withHidden: false, ...flags });
const recalled = async (account: string, flags: object = {}) => (await recall(account, flags)).items.map(({ id }: any) => id);

function noteOf(account: string, id: number, changes: Partial<Content> = {}, recordChanges: object = {}): Note {
  const content: Content = { domain: "journal", title: `Wpis ${id}`, text: "Nic.", people: [], topics: [], fields: [], corrects: [], replaces: [], disputes: [], closes: [], ...changes };
  const at = office.now - 1000 + id;
  const seal = office.agents.get(account)!.seal("record", {
    subject: account, resource: `data/memory/agent/${account}`, recordId: `m-${id}`, kind: "note", seq: id, createdAt: at, bodySha256: sha256Hex(Buffer.from(JSON.stringify(content))), ...recordChanges,
  });
  return { id, messageId: `m-${id}`, at, content, seal };
}

async function bring(deed: string, body: object, password = "haslo") {
  const response = await fetch(`${door}/${deed}`, { method: "POST", headers: { "content-type": "application/json", authorization: `Bearer ${password}` }, body: JSON.stringify(body) });
  return response.ok ? response.json() : response.status;
}

test("a note is found by any form of its words, the best one first", async () => {
  await bring("enter", { account: "mimir", notes: [
    noteOf("mimir", 1, { title: "Zegar na wieży", text: "Stanął w południe. Zegarmistrz obejrzał zegar i sprężynę." }),
    noteOf("mimir", 2, { title: "Rozmowa o pieczęciach", text: "Pieczęć urzędu wisi na sznurze; o zegarze ani słowa więcej, choć rozmowa trwała długo i dotyczyła wielu innych spraw.", people: ["Hugin"] }),
    noteOf("mimir", 3, { domain: "operations", title: "Obiecany list", text: "Napiszę do braci.", topics: ["zegary"] }),
  ] });
  assert.deepEqual(await found("mimir", "zegarem"), [1, 3, 2]);
  assert.deepEqual(await found("mimir", "pieczęć"), [2]);
  assert.deepEqual(await found("mimir", "BRAT"), [3]);
  assert.deepEqual(await found("mimir", "hugin"), [2]);
  assert.deepEqual((await found("mimir", "sprężyna pieczęć zegar")).sort(), [1, 2, 3]);
  assert.deepEqual(await found("mimir", "kalendarz"), []);
  assert.deepEqual(await found("mimir", "zegar", { domain: "operations" }), [3]);
  assert.deepEqual(await found("mimir", "zegar", { first: 1 }), [1]);
  const { items: [first, , last], through } = await search("mimir", "zegar");
  assert.equal(through, 3);
  assert.equal(first.from, "Stanął w południe. Zegarmistrz obejrzał ".length);
  assert.ok(first.score > last.score && last.score > 0);
  // Under a topic only, so there is no place in the text to show.
  assert.equal((await search("mimir", "zegar", { domain: "operations" })).items[0].from, null);
  for (const asked of ["", " , ", "x".repeat(201), Array.from({ length: 17 }, (_, number) => `a${number}`).join(" ")]) assert.equal(await search("mimir", asked), "BAD_VALUE", asked);
  assert.equal(await search("mimir", "zegar", { domain: "machiny" }), "BAD_VALUE");
  for (const first of [0, 51]) assert.equal(await search("mimir", "zegar", { first }), "BAD_VALUE");
});

test("nobody finds anything of another, not even with a right", async () => {
  assert.deepEqual(await search("hugin", "zegar"), { items: [], through: 0 });
  office.writeGrant("hugin", { resource: "data/memory/agent", scope: "subtree", actions: ["read"] });
  assert.equal(await ask("hugin", '{ search(words: "zegar", withHidden: true) { through } }', {}, "data/memory/agent/mimir"), "BODY_MISMATCH");
  assert.equal(await ask("hugin", "{ around(id: 1) { through } }"), "NOT_FOUND");
});

test("the side door wants the password, and the signature of the author", async () => {
  for (const deed of ["enter", "forget", "progress"]) assert.equal(await bring(deed, { account: "mimir", notes: [] }, "inne"), 403);
  assert.deepEqual(await bring("progress", { account: "mimir" }), { last: 3, messageId: "m-3" });
  const forged = { ...noteOf("munin", 2), content: noteOf("munin", 2, { text: "Podmiana o zegarze." }).content };
  const foreign = noteOf("mimir", 3, { text: "Cudzy zegar." });
  await bring("enter", { account: "munin", notes: [noteOf("munin", 1, { text: "Zegar." }), forged, foreign, noteOf("munin", 4, { text: "Zegarek i zegar." })] });
  assert.deepEqual(await found("munin", "zegar"), [1, 4]);
  const { notes, skipped, through } = await ask("munin", "{ map { notes skipped through } }");
  assert.deepEqual([notes, skipped, through], [2, 2, 4], "what stays out does not keep the next ones out");
});

test("notes are recalled by domain, person, topic and time, without those that are over", async () => {
  await bring("enter", { account: "sindri", notes: [
    noteOf("sindri", 1, { domain: "operations", title: "Obiecałem młot", people: ["Brokkr"], topics: ["młot"] }),
    noteOf("sindri", 2, { title: "Ogień", people: ["brokkr", "Ran"], topics: ["Młot", "ogień"] }),
    noteOf("sindri", 3, { domain: "operations", title: "Młot oddany", people: ["Brokkr"], closes: [1] }),
    noteOf("sindri", 4, { title: "Ognia więcej", corrects: [2], topics: ["ogień"] }),
  ] });
  assert.deepEqual(await recalled("sindri"), [4, 3, 2]);
  assert.deepEqual(await recalled("sindri", { withHidden: true }), [4, 3, 2, 1]);
  assert.deepEqual(await recalled("sindri", { person: " BROKKR " }), [3, 2]);
  assert.deepEqual(await recalled("sindri", { person: "Brokkr", topic: "młot", withHidden: true }), [2, 1]);
  assert.deepEqual(await recalled("sindri", { domain: "operations", person: "Ran" }), []);
  const at = (id: number) => office.now - 1000 + id;
  assert.deepEqual(await recalled("sindri", { since: at(2), until: at(3) }), [3, 2]);
  assert.deepEqual(await recall("sindri", { first: 2 }).then(({ items, next, through }) => [items.length, next, through]), [2, 3, 4]);
  assert.deepEqual(await recall("sindri", { first: 2, before: 3 }).then(({ items, next }) => [items.map(({ id }: any) => id), next]), [[2], null]);
  assert.deepEqual((await recall("sindri", { topic: "młot" })).items[0].later, [{ relation: "corrects", by: 4 }]);
  for (const first of [0, 101]) assert.equal(await recall("sindri", { first }), "BAD_VALUE");
  assert.equal(await recall("sindri", { domain: "codex" }), "BAD_VALUE");
  // A note that is over is not found either, unless somebody asks for it.
  assert.deepEqual(await found("sindri", "obiecać"), []);
  assert.deepEqual(await found("sindri", "obiecać", { withHidden: true }), [1]);
});

test("a map tells what there is, and stays small", async () => {
  const MAP = "{ map { notes hidden skipped domains { name notes last fields { name values { name notes } more } } moreDomains people { items { name notes } more } topics { items { name notes } more } open { items { id } more } through } }";
  assert.deepEqual(await ask("sindri", MAP), {
    notes: 4, hidden: 1, skipped: 0, through: 4,
    domains: [{ name: "operations", notes: 2, last: office.now - 997, fields: [] }, { name: "journal", notes: 2, last: office.now - 996, fields: [] }], moreDomains: 0,
    people: { items: [{ name: "Brokkr", notes: 3 }, { name: "Ran", notes: 1 }], more: 0 }, topics: { items: [{ name: "Młot", notes: 2 }, { name: "ogień", notes: 2 }], more: 0 },
    open: { items: [{ id: 3 }], more: 0 },
  });
  await bring("enter", { account: "ran", notes: Array.from({ length: 40 }, (_, index) => noteOf("ran", index + 1, { domain: "operations", people: [`Osoba ${index}`], topics: ["fala"] })) });
  const { people, open } = await ask("ran", MAP);
  assert.deepEqual([people.items.length, people.more, open.items.length, open.more, open.items[0].id], [15, 25, 10, 30, 40]);
  assert.deepEqual(await ask("root", MAP), { notes: 0, hidden: 0, skipped: 0, domains: [], moreDomains: 0, people: { items: [], more: 0 }, topics: { items: [], more: 0 }, open: { items: [], more: 0 }, through: 0 });
});

test("domains and fields that the agent made up itself are listed like the rest", async () => {
  office.agents.set("volundr", new TestKey());
  office.writeKeys();
  const machine = (id: number, state: string, inventor: string) =>
    noteOf("volundr", id, { domain: "machiny", fields: [{ name: "stan", value: state }, { name: "wynalazca", value: inventor }] });
  await bring("enter", { account: "volundr", notes: [
    machine(1, "szkic", "Jan Heweliusz"), machine(2, "zbadane", "jan heweliusz"), noteOf("volundr", 3), machine(4, "szkic", "Solski"),
    noteOf("volundr", 5, { domain: "piece", fields: [{ name: "stan", value: "szkic" }] }),
  ] });
  const ids = (flags: object) => recalled("volundr", flags);
  assert.deepEqual(await ids({ domain: "machiny" }), [4, 2, 1]);
  assert.deepEqual(await ids({ domain: "machiny", fields: [{ name: "stan", value: "SZKIC" }] }), [4, 1]);
  assert.deepEqual(await ids({ domain: "machiny", fields: [{ name: "stan", value: "szkic" }, { name: "wynalazca", value: "Jan Heweliusz" }] }), [1]);
  assert.deepEqual(await ids({ domain: "machiny", fields: [{ name: "kolor", value: "szkic" }] }), []);
  for (const flags of [{ fields: [{ name: "stan", value: "szkic" }] }, { domain: "nieznana" }, { domain: "machiny", fields: Array.from({ length: 17 }, () => ({ name: "stan", value: "szkic" })) }]) {
    assert.equal(await recall("volundr", flags), "BAD_VALUE");
  }
  assert.deepEqual(await found("volundr", "Heweliusza"), [2, 1]);
  assert.deepEqual(await found("volundr", "szkice", { domain: "piece" }), [5]);

  const { domains, moreDomains } = await ask("volundr", "{ map { domains { name notes fields { name values { name notes } more } } moreDomains } }");
  assert.deepEqual(domains, [
    { name: "journal", notes: 1, fields: [] },
    { name: "piece", notes: 1, fields: [{ name: "stan", values: [{ name: "szkic", notes: 1 }], more: 0 }] },
    { name: "machiny", notes: 3, fields: [
      { name: "stan", values: [{ name: "szkic", notes: 2 }, { name: "zbadane", notes: 1 }], more: 0 },
      { name: "wynalazca", values: [{ name: "jan heweliusz", notes: 2 }, { name: "Solski", notes: 1 }], more: 0 },
    ] },
  ]);
  assert.equal(moreDomains, 0);
  await bring("enter", { account: "volundr", notes: Array.from({ length: 40 }, (_, index) => noteOf("volundr", index + 6, { domain: `d${index}`, fields: [] })) });
  const many = await ask("volundr", "{ map { domains { name } moreDomains } }");
  assert.deepEqual([many.domains.length, many.domains[1].name, many.moreDomains], [33, "d39", 10]);
});

test("around a note lies what it says, what is said of it, and where the links lead", async () => {
  await bring("enter", { account: "sindri", notes: [
    noteOf("sindri", 5, { text: "Zob. #note:2, #note:99 i #letter:hugin:7f3a." }), noteOf("sindri", 6, { text: "Też #note:2.", disputes: [4] }),
  ] });
  const around = (id: number) => ask("sindri", `query($id: Int!) { around(id: $id) { note { id } says { relation note { id } } later { relation note { id title } } links { id } linkedFrom { id } moreLinkedFrom letters unknown through } }`, { id });
  assert.deepEqual(await around(5), { note: { id: 5 }, says: [], later: [], links: [{ id: 2 }], linkedFrom: [], moreLinkedFrom: 0, letters: ["hugin:7f3a"], unknown: [99], through: 6 });
  assert.deepEqual(await around(2), {
    note: { id: 2 }, says: [], later: [{ relation: "corrects", note: { id: 4, title: "Ognia więcej" } }], links: [], linkedFrom: [{ id: 6 }, { id: 5 }], moreLinkedFrom: 0, letters: [], unknown: [], through: 6,
  });
  assert.deepEqual((await around(4)).says, [{ relation: "corrects", note: { id: 2 } }]);
  assert.equal(await around(99), "NOT_FOUND");
});

test("after a theft of the key the notes are found still, with a warning", async () => {
  const old = office.agents.get("munin")!;
  office.agents.set("munin", new TestKey());
  office.extraKeys = [old.entry("agent", "munin", "revoked")];
  office.writeKeys();
  assert.deepEqual((await search("munin", "zegar")).items.map(({ note }: any) => note.flaw), ["KEY_REVOKED", "KEY_REVOKED"]);
  assert.equal((await recall("munin")).items[0].flaw, "KEY_REVOKED");
  // The same when everything is brought again.
  await bring("forget", { account: "munin" });
  assert.deepEqual(await bring("progress", { account: "munin" }), { last: 0, messageId: "" });
  const fresh = office.agents.get("munin")!;
  office.agents.set("munin", old);
  const note = noteOf("munin", 1, { text: "Zegar." });
  office.agents.set("munin", fresh);
  await bring("enter", { account: "munin", notes: [note] });
  assert.deepEqual((await search("munin", "zegar")).items.map(({ note }: any) => [note.id, note.flaw]), [[1, "KEY_REVOKED"]]);
});
