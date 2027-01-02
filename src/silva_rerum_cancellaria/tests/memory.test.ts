/** The memory behind the gate, over real HTTP: whose it is, what is signed, and what becomes of a note. */

import assert from "node:assert/strict";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { after, before, test } from "node:test";
import { Gate, sha256Hex } from "shared-auth";
import { createService } from "shared-service";
import { OfficeFixture, TestKey } from "../../shared/lib/auth/tests/office-fixture.ts";
import { operations, schema } from "../src/api.ts";
import { MemoryDomains } from "./memory-domains.ts";
import { MemoryNotes } from "./memory-notes.ts";

const office = new OfficeFixture();
for (const name of ["munin", "sindri", "brokkr", "ran"]) office.agents.set(name, new TestKey());
office.writeKeys();
const notes = new MemoryNotes();
const domains = new MemoryDomains();
/** What Metrica Regni would answer. */
let isListed = true;
let server: Server;
let url: string;
let lastNumber = 0;

before(async () => {
  console.warn = () => undefined;
  const gate = new Gate("silva_rerum_cancellaria", office.files, office.clock);
  const app = createService({ gate, schema, operations: operations(notes, domains, { list: async () => isListed }, gate, office.clock), health: () => ({}) });
  await new Promise<void>((resolve) => void (server = app.listen(0, "127.0.0.1", resolve)));
  url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
after(() => (server.close(), office.remove()));

async function send(account: string, action: string, query: string, variables: object = {}, resource = `data/memory/agent/${account}`) {
  const body = JSON.stringify({ query, variables });
  const headers = { "x-agents-seal": office.request(account, "silva_rerum_cancellaria", action, resource, body) };
  const { data, errors } = await (await fetch(`${url}/graphql`, { method: "POST", headers, body })).json() as any;
  return errors === undefined ? Object.values(data)[0] as any : errors[0].extensions.code;
}

const PLAIN = { domain: "journal", title: "Zegar stanął", text: "Sprężyna pękła.", people: [], topics: [], fields: [], corrects: [], replaces: [], disputes: [], closes: [] };
const turn = (account: string) => send(account, "read", "{ nextNote { id at } }");
const memory = (account: string) => send(account, "read", "{ memory { domains { name purpose fields { name isRequired values } isOpen isOwn notes flaw } last missing missingVersions } }");
const note = (account: string, id: number) =>
  send(account, "read", "query($id: Int!) { note(id: $id) { id at domain title text people topics fields { name value } corrects replaces disputes closes later { relation by } flaw } }", { id });
const list = (account: string, flags: object = {}) =>
  send(account, "read", "query($domain: String, $withHidden: Boolean!, $before: Int, $first: Int! = 50) { notes(domain: $domain, withHidden: $withHidden, before: $before, first: $first) { items { id title later { relation by } } next } }",
    { withHidden: false, ...flags });
const ids = async (account: string, flags: object = {}) => (await list(account, flags)).items.map(({ id }: { id: number }) => id);

/** recordChanges: what the signature says otherwise than the note; changes: what the note says. */
async function remember(account: string, changes: object = {}, options: Parameters<typeof keep>[2] = {}) {
  const kept = await keep(account, changes, options);
  return kept.note ?? kept;
}

async function keep(account: string, changes: object = {}, { number = `m-${lastNumber += 1}`, recordChanges = {}, key = office.agents.get(account)! } = {}) {
  const { id, at } = await turn(account);
  const content = { ...PLAIN, ...changes };
  const seal = key.seal("record", {
    subject: account, resource: `data/memory/agent/${account}`, recordId: number, kind: "note", seq: id, createdAt: at,
    bodySha256: sha256Hex(Buffer.from(JSON.stringify(content))), ...recordChanges,
  });
  return send(account, "append", `mutation($domain: String!, $title: String!, $text: String!, $people: [String!]!, $topics: [String!]!, $fields: [FieldValueInput!]!, $corrects: [Int!]!, $replaces: [Int!]!, $disputes: [Int!]!, $closes: [Int!]!, $number: ID!, $seal: Seal!) {
    remember(domain: $domain, title: $title, text: $text, people: $people, topics: $topics, fields: $fields, corrects: $corrects, replaces: $replaces, disputes: $disputes, closes: $closes, clientMessageId: $number, seal: $seal) { note { id at domain title later { relation by } } listed unknownLinks }
  }`, { ...content, number, seal });
}

const MACHINES = { name: "machiny", purpose: "Dawne wynalazki", fields: [{ name: "stan", isRequired: true, values: ["szkic", "zbadane"] }, { name: "wynalazca", isRequired: false, values: [] }], isOpen: true };
const VERSION = "{ id at purpose fields { name isRequired values } isOpen flaw }";

/** Signs and sends a description of a domain. */
async function describe(account: string, changes: object = {}, { number = `d-${lastNumber += 1}`, recordChanges = {} } = {}) {
  const content = { ...MACHINES, ...changes };
  const next = await send(account, "read", "query($name: String!) { nextVersion(name: $name) { id at } }", { name: content.name });
  if (typeof next === "string") return next;
  const seal = office.agents.get(account)!.seal("record", {
    subject: account, resource: `data/memory/agent/${account}`, recordId: number, kind: "domain", seq: next.id, createdAt: next.at,
    bodySha256: sha256Hex(Buffer.from(JSON.stringify(content))), ...recordChanges,
  });
  return send(account, "append", `mutation($name: String!, $purpose: String!, $fields: [FieldInput!]!, $isOpen: Boolean!, $number: ID!, $seal: Seal!) {
    describe(name: $name, purpose: $purpose, fields: $fields, isOpen: $isOpen, clientMessageId: $number, seal: $seal) { version ${VERSION} previous ${VERSION} similar { name } }
  }`, { ...content, number, seal });
}
const domain = (account: string, name: string) =>
  send(account, "read", `query($name: String!) { domain(name: $name) { domain { name purpose fields { name isRequired values } isOpen isOwn notes flaw } versions ${VERSION} } }`, { name });
const IN_MACHINES = { domain: "machiny", fields: [{ name: "stan", value: "szkic" }] };

test("a note is kept as it was signed, and only its author finds it", async () => {
  assert.deepEqual(await turn("mimir"), { id: 1, at: office.now });
  const text = "Ząb „pękł”,\n\tżółw \\ \"cudzysłów\" \u2028 🕰 \u0001\u007f";
  assert.deepEqual(await remember("mimir", { text, people: ["Hugin", "Ran"], topics: ["zegar"] }), { id: 1, at: office.now, domain: "journal", title: PLAIN.title, later: [] });
  assert.deepEqual(await note("mimir", 1), { ...PLAIN, id: 1, at: office.now, text, people: ["Hugin", "Ran"], topics: ["zegar"], later: [], flaw: null });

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

test("an agent makes a domain, changes it, closes it and opens it again, and no note is lost", async () => {
  office.agents.set("volundr", new TestKey());
  office.writeKeys();
  const { name, ...first } = MACHINES;
  assert.equal(await remember("volundr", IN_MACHINES), "BAD_VALUE");
  assert.deepEqual(await describe("volundr"), { version: { ...first, id: 1, at: office.now, flaw: null }, previous: null, similar: [] });
  assert.equal((await remember("volundr", IN_MACHINES)).domain, "machiny");
  assert.deepEqual(await ids("volundr", { domain: "machiny" }), [1]);
  assert.deepEqual((await note("volundr", 1)).fields, IN_MACHINES.fields);

  // From now on other fields are wanted; what was written before stays as it is.
  const changed = await describe("volundr", { purpose: "Wynalazki i ich losy", fields: [{ name: "rok", isRequired: true, values: [] }] });
  assert.deepEqual([changed.version.id, changed.previous.purpose, changed.similar], [2, "Dawne wynalazki", []]);
  assert.equal(await remember("volundr", IN_MACHINES), "BAD_VALUE");
  await remember("volundr", { domain: "machiny", fields: [{ name: "rok", value: "1650" }] });
  assert.deepEqual((await note("volundr", 1)).fields, IN_MACHINES.fields);

  const closed = { purpose: "Wynalazki i ich losy", fields: [], isOpen: false };
  assert.equal((await describe("volundr", closed)).version.isOpen, false);
  assert.equal(await remember("volundr", { domain: "machiny" }), "BAD_VALUE");
  assert.deepEqual(await ids("volundr", { domain: "machiny" }), [2, 1]);
  await describe("volundr", { ...closed, isOpen: true });
  await remember("volundr", { domain: "machiny" });
  const { domain: now, versions } = await domain("volundr", "machiny");
  assert.deepEqual([now.isOwn, now.isOpen, now.notes, now.flaw, versions.map(({ id }: { id: number }) => id)], [true, true, 3, null, [4, 3, 2, 1]]);

  // Another agent knows nothing of it, and may have one of the same name.
  assert.equal(await domain("hugin", "machiny"), "BAD_VALUE");
  assert.equal(await list("hugin", { domain: "machiny" }), "BAD_VALUE");
  assert.equal((await describe("hugin")).version.id, 1);
  assert.equal(await send("hugin", "read", '{ domain(name: "machiny") { domain { name } } }', {}, "data/memory/agent/volundr"), "BODY_MISMATCH");
});

test("a description sent again, or wished for a second time, makes one version", async () => {
  const first = await describe("munin", {}, { number: "opis" });
  for (const number of ["opis", "inny"]) assert.deepEqual(await describe("munin", {}, { number }), { version: first.version, previous: first.version, similar: [] });
  assert.equal(await describe("munin", { purpose: "Co innego" }, { number: "opis" }), "CONFLICT");
  await describe("munin", { purpose: "Co innego" });
  // An old description under its old number would take back what came after it.
  assert.equal(await describe("munin", {}, { number: "opis" }), "CONFLICT");
  assert.deepEqual((await domain("munin", "machiny")).versions.map(({ id }: { id: number }) => id), [2, 1]);
  // The signature is for this description, and for nothing of another kind.
  for (const recordChanges of [{ kind: "note" }, { bodySha256: sha256Hex(Buffer.from("x")) }, { resource: "data/memory/agent/hugin" }]) assert.equal(await describe("munin", { purpose: "x" }, { recordChanges }), "BODY_MISMATCH");
  for (const recordChanges of [{ seq: 1 }, { seq: 9 }, { createdAt: office.now - 61 }]) assert.equal(await describe("munin", { purpose: "x" }, { recordChanges }), "OUT_OF_TURN");
  assert.equal(await remember("munin", IN_MACHINES, { recordChanges: { kind: "domain" } }), "BODY_MISMATCH");
});

test("a domain has a name of its own, a purpose in one line and sensible fields", async () => {
  for (const name of ["", "x", "Machiny", "pieczęcie", "a b", "1a", "a/b", "a".repeat(33), "constructor ", "operations", "journal", "codex", "rooms"]) assert.equal(await describe("ran", { name }), "BAD_VALUE", name);
  for (const purpose of ["", " x", "a\nb", "x".repeat(161)]) assert.equal(await describe("ran", { purpose }), "BAD_VALUE", purpose);
  const field = { name: "stan", isRequired: false, values: [] as string[] };
  for (const fields of [
    [field, field], [{ ...field, name: "Stan" }], [{ ...field, values: ["a", "A"] }], [{ ...field, values: [""] }], [{ ...field, values: ["x".repeat(65)] }],
    [{ ...field, values: Array.from({ length: 17 }, (_, index) => `v${index}`) }], Array.from({ length: 17 }, (_, index) => ({ ...field, name: `p${index}` })),
  ]) assert.equal(await describe("ran", { fields }), "BAD_VALUE", JSON.stringify(fields));
  assert.equal(await describe("ran", { isOpen: false }), "BAD_VALUE", "there is nothing to close yet");

  await describe("ran", { name: "constructor" });
  await describe("ran");
  const say = (...fields: [string, string][]) => remember("ran", { domain: "machiny", fields: fields.map(([name, value]) => ({ name, value })) });
  for (const fields of [[], [["stan", "zepsute"]], [["stan", "Szkic"]], [["wynalazca", "Heweliusz"]], [["stan", "szkic"], ["stan", "szkic"]], [["stan", "szkic"], ["kolor", "x"]],
    [["stan", "szkic"], ["wynalazca", ""]], [["stan", "szkic"], ["wynalazca", "x".repeat(65)]]] as [string, string][][]) assert.equal(await say(...fields), "BAD_VALUE", JSON.stringify(fields));
  assert.equal((await say(["wynalazca", "Jan Heweliusz, Gdańsk"], ["stan", "zbadane"])).id, 1);
  assert.equal(await remember("ran", { fields: [{ name: "stan", value: "szkic" }] }), "BAD_VALUE", "a fixed domain has no fields");
  notes.tamper("ran", () => []);
  domains.tamper("ran", () => []);
});

test("a new domain much like another one is told of it, and there are not too many", async () => {
  office.agents.set("bragi", new TestKey());
  office.writeKeys();
  const similar = async (name: string) => (await describe("bragi", { name })).similar.map((other: { name: string }) => other.name);
  assert.deepEqual(await similar("machiny"), []);
  assert.deepEqual(await similar("machina"), ["machiny"]);
  assert.deepEqual(await similar("dziennik"), []);
  assert.deepEqual(await similar("journals"), ["journal"]);
  assert.deepEqual(await similar("pies"), []);
  assert.deepEqual(await similar("piec"), ["pies"]);
  for (let index = 6; index < 32; index += 1) await describe("bragi", { name: `q${index}` });
  assert.equal(await describe("bragi", { name: "ostatnia" }), "BAD_VALUE");
  // What is there already may still change, and a closed one makes room.
  assert.equal((await describe("bragi", { name: "pies", purpose: "Psy" })).version.purpose, "Psy");
  await describe("bragi", { name: "pies", purpose: "Psy", isOpen: false });
  assert.equal((await describe("bragi", { name: "ostatnia" })).version.isOpen, true);
  assert.equal(await describe("bragi", { name: "pies", purpose: "Psy" }), "BAD_VALUE");
});

test("a description that somebody changed or took away is told of", async () => {
  const state = async () => {
    const { domains: [own], missingVersions } = await memory("munin").then((all) => ({ ...all, domains: all.domains.filter(({ isOwn }: { isOwn: boolean }) => isOwn) }));
    return [own.purpose, own.flaw, missingVersions];
  };
  assert.deepEqual(await state(), ["Co innego", null, 0]);
  domains.tamper("munin", ([first, second]) => [first!, { ...second!, content: { ...second!.content, purpose: "Podmiana" } }]);
  assert.deepEqual(await state(), ["Podmiana", "BODY_MISMATCH", 0]);
  domains.tamper("munin", ([, second]) => [second!]);
  assert.equal((await state())[2], 1);
  domains.tamper("munin", () => []);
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
  for (const domain of ["nieznana", "codex", "sources", "rooms", "", "constructor"]) assert.equal(await remember("mimir", { domain }), "BAD_VALUE", domain);
  assert.equal(await list("mimir", { domain: "nieznana" }), "BAD_VALUE");
  for (const title of ["", " ", " x", "x ", "a\nb", "a\u2028b", "a\u001bb", "x".repeat(161)]) assert.equal(await remember("mimir", { title }), "BAD_VALUE", JSON.stringify(title));
  for (const label of ["", " ", " x", "a\nb", "x".repeat(65)]) for (const kind of ["people", "topics"]) assert.equal(await remember("mimir", { [kind]: [label] }), "BAD_VALUE", JSON.stringify(label));
  assert.equal(await remember("mimir", { topics: Array.from({ length: 17 }, (_, number) => `t${number}`) }), "BAD_VALUE");
  for (const text of ["", " \n", "x".repeat(100_001)]) assert.equal(await remember("mimir", { text }), "BAD_VALUE");
  for (const number of ["", "a:b", "x".repeat(65)]) assert.equal(await remember("mimir", {}, { number, recordChanges: { recordId: "x" } }), "BAD_VALUE");
  assert.equal((await remember("mimir", { title: "x".repeat(160), text: "x".repeat(100_000) })).title.length, 160);
});

test("a list carries no texts", async () => {
  assert.equal(await send("mimir", "read", "{ notes(withHidden: false) { items { text } } }"), "BAD_REQUEST");
});

test("the receipt tells of links that lead nowhere, and whether the lists have the note", async () => {
  const text = "Zob. #note:1, #note:900 i #letter:hugin:7";
  const receipt = await keep("mimir", { text });
  assert.deepEqual([receipt.listed, receipt.unknownLinks], [true, [900]]);
  isListed = false;
  const { note: { id }, listed, unknownLinks } = await keep("mimir", { text: `To ja: #note:${receipt.note.id + 1}` });
  assert.deepEqual([id, listed, unknownLinks], [receipt.note.id + 1, false, [id]]);
  isListed = true;
});

test("an excerpt shows the place that was found, in one line and only from one's own notes", async () => {
  const before = (await turn("mimir")).id;
  const text = `${"Dawno temu ".repeat(40)}\n\n\tpękła sprężyna ${"zegara ".repeat(60)}`;
  const { id } = await remember("mimir", { text });
  const excerpts = (account: string, places: object[]) =>
    send(account, "read", "query($places: [Place!]!) { excerpts(places: $places) { items { id text flaw } last } }", { places });
  const { items: [middle, start, all], last } = await excerpts("mimir", [{ id, from: text.indexOf("sprężyna") }, { id }, { id: 1, from: 999 }, { id: 999 }]);
  assert.equal(last, before);
  assert.match(middle.text, /^…(temu |Dawno )+.*pękła sprężyna zegara .*zegara…$/);
  assert.ok(middle.text.length <= 182 && !/\s\s|\n/.test(middle.text));
  assert.match(start.text, /^Dawno temu .* (temu|Dawno)…$/);
  assert.deepEqual([middle.flaw, all.id], [null, 1]);
  assert.deepEqual(await excerpts("hugin", [{ id }]), { items: [], last: 0 });
  // One endless word, cut in the middle of a clock face.
  const { id: endless } = await remember("mimir", { text: "🕰".repeat(500) });
  const [{ text: clocks }] = (await excerpts("mimir", [{ id: endless, from: 501 }])).items;
  assert.match(clocks, /^…(🕰)+…$/u);
  assert.equal(await excerpts("mimir", Array.from({ length: 51 }, () => ({ id }))), "BAD_VALUE");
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
