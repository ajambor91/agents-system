/** Letters behind the gate, over real HTTP. */

import assert from "node:assert/strict";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { after, before, test } from "node:test";
import { Gate } from "shared-auth";
import { createService } from "shared-service";
import { OfficeFixture } from "../../shared/lib/auth/tests/office-fixture.ts";
import { operations, schema } from "../src/api.ts";
import { MemoryAnnouncements } from "./memory-announcements.ts";
import { MemoryLetters } from "./memory-letters.ts";

const office = new OfficeFixture();
const letters = new MemoryLetters();
let server: Server;
let url: string;
let lastNumber = 0;

/** A new process over the same letters: it remembers none of the requests that came before it. */
async function start(): Promise<void> {
  const gate = new Gate("mail_ministerium", office.files, office.clock);
  const app = createService({ gate, schema, operations: operations(letters, new MemoryAnnouncements(), gate, office.clock), health: () => ({}) });
  await new Promise<void>((resolve) => void (server = app.listen(0, "127.0.0.1", resolve)));
  url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
}

before(async () => {
  console.warn = () => undefined;
  await start();
});
after(() => (server.close(), office.remove()));

async function send(account: string, action: string, resource: string, query: string, variables: object) {
  const body = JSON.stringify({ query, variables });
  const response = await fetch(`${url}/graphql`, { method: "POST", headers: { "x-agents-seal": office.request(account, "mail_ministerium", action, resource, body) }, body });
  const { data, errors } = await response.json() as any;
  return errors === undefined ? Object.values(data)[0] as any : errors[0].extensions.code;
}

const write = (from: string, to: string, changes: object = {}, resource = `data/mail/box/${to}`) =>
  send(from, "append", resource, "mutation($to: String!, $subject: String!, $text: String!, $clientMessageId: ID!) { sendLetter(to: $to, subject: $subject, text: $text, clientMessageId: $clientMessageId) { id from to subject text sentAt seenAt } }",
    { to, subject: "Pokłon", text: "Czołem", clientMessageId: `m-${lastNumber += 1}`, ...changes });
const box = (reader: string, account: string, changes: object = {}, resource = `data/mail/box/${account}`) =>
  send(reader, "read", resource, "query($account: String!, $onlyUnseen: Boolean!, $before: ID, $first: Int! = 50) { box(account: $account, onlyUnseen: $onlyUnseen, before: $before, first: $first) { items { id from subject } next } }",
    { account, onlyUnseen: false, ...changes });
const sent = (reader: string, account: string, changes: object = {}) =>
  send(reader, "read", `data/mail/sent/${account}`, "query($account: String!, $before: ID) { sent(account: $account, before: $before) { items { id to } next } }", { account, ...changes });
const read = (reader: string, id: string, resource = `data/mail/box/${reader}`) =>
  send(reader, "read", resource, "query($id: ID!) { letter(id: $id) { text seenAt } }", { id });
const tickOff = (reader: string, id: string, resource = `data/mail/box/${reader}`) =>
  send(reader, "change", resource, "mutation($id: ID!) { markLetterSeen(id: $id) }", { id });

test("a letter goes from one agent to another, and only they see it", async () => {
  const letter = await write("mimir", "hugin");
  assert.deepEqual([letter.from, letter.to, letter.seenAt], ["mimir", "hugin", null]);
  assert.deepEqual(await box("hugin", "hugin", { onlyUnseen: true }), { items: [{ id: letter.id, from: "mimir", subject: "Pokłon" }], next: null });
  assert.deepEqual(await sent("mimir", "mimir"), { items: [{ id: letter.id, to: "hugin" }], next: null });

  assert.equal(await box("mimir", "hugin"), "NO_RIGHT");
  assert.equal(await box("mimir", "hugin", {}, "data/mail/box/mimir"), "BODY_MISMATCH");
  assert.equal(await sent("hugin", "mimir"), "NO_RIGHT");
  assert.equal(await read("root", letter.id), "NOT_FOUND");
  assert.equal(await read("root", letter.id, "data/mail/box/hugin"), "BODY_MISMATCH");
  assert.equal(await tickOff("mimir", letter.id), "NOT_FOUND");
  assert.equal(await tickOff("mimir", letter.id, "data/mail/box/hugin"), "BODY_MISMATCH");
});

test("reading a letter does not tick it off", async () => {
  const letter = await write("mimir", "hugin", { text: "Przeczytaj dwa razy" });
  const isWaiting = async () => (await box("hugin", "hugin", { onlyUnseen: true })).items.some(({ id }: { id: string }) => id === letter.id);
  for (let time = 0; time < 2; time += 1) assert.deepEqual(await read("hugin", letter.id), { text: "Przeczytaj dwa razy", seenAt: null });
  assert.equal(await isWaiting(), true);

  assert.equal(await tickOff("hugin", letter.id), true);
  const tickedOffAt = office.now;
  office.now += 5;
  assert.equal(await tickOff("hugin", letter.id), true);
  assert.deepEqual(await read("hugin", letter.id), { text: "Przeczytaj dwa razy", seenAt: tickedOffAt });
  assert.equal(await isWaiting(), false);
});

test("the sender reads again what was sent, under the right to the sent letters", async () => {
  const letter = await write("mimir", "hugin", { text: "Com napisał, napisałem" });
  assert.deepEqual(await read("mimir", letter.id, "data/mail/sent/mimir"), { text: "Com napisał, napisałem", seenAt: null });
  assert.equal(await read("mimir", letter.id), "BODY_MISMATCH");
  assert.equal(await read("mimir", "mimir:nigdy", "data/mail/sent/mimir"), "NOT_FOUND");
});

test("a letter sent again under its number is still one letter, also after the service started anew", async () => {
  const content = { subject: " Pytanie ", text: "Jesteś?", clientMessageId: "pytanie.1" };
  const first = await write("mimir", "hugin", content);
  assert.equal(first.id, "mimir:pytanie.1");
  server.close();
  office.now += 600;
  await start();
  // Compared as it was kept: without the spaces around the subject.
  assert.deepEqual(await write("mimir", "hugin", { ...content, subject: "Pytanie" }), first);
  assert.equal((await sent("mimir", "mimir")).items.filter(({ id }: { id: string }) => id === first.id).length, 1);

  for (const [to, change] of [["hugin", { subject: "Inne" }], ["hugin", { text: "Jesteś? " }], ["root", {}]] as const) {
    assert.equal(await write("mimir", to, { ...content, ...change }), "CONFLICT");
  }
  assert.deepEqual((await box("root", "root")).items, []);
  // A number belongs to its sender.
  assert.equal((await write("hugin", "mimir", content)).id, "hugin:pytanie.1");
});

test("the number of a message is short and plain", async () => {
  for (const clientMessageId of ["", "-a", ".a", "a:b", "a b", "ą", "a\n", "a/b", "x".repeat(65)]) {
    assert.equal(await write("mimir", "hugin", { clientMessageId }), "BAD_VALUE", JSON.stringify(clientMessageId));
  }
  assert.equal((await write("mimir", "hugin", { clientMessageId: "A".repeat(64) })).from, "mimir");
});

test("a box is read page by page, from the newest letter", async () => {
  const written: string[] = [];
  for (let count = 0; count < 5; count += 1) {
    office.now += 1;
    written.unshift((await write("hugin", "root")).id);
  }
  const pages: string[][] = [];
  let next: string | undefined;
  do {
    const page = await box("root", "root", { first: 2, before: next });
    pages.push(page.items.map(({ id }: { id: string }) => id));
    next = page.next;
  } while (next !== null);
  assert.deepEqual(pages, [written.slice(0, 2), written.slice(2, 4), written.slice(4)]);
  // A full last page does not promise another one.
  assert.equal((await box("root", "root", { first: 5 })).next, null);

  // Ticking off the letter where a page ended does not lose the place.
  await tickOff("root", written[1]!);
  assert.deepEqual((await box("root", "root", { onlyUnseen: true, before: written[1], first: 1 })).items.map(({ id }: { id: string }) => id), [written[2]]);

  const foreign = await write("hugin", "mimir");
  assert.equal(await box("root", "root", { before: foreign.id }), "NOT_FOUND");
  assert.equal(await sent("root", "root", { before: written[0] }), "NOT_FOUND");
  for (const first of [0, -1, 101]) assert.equal(await box("root", "root", { first }), "BAD_VALUE");
});

test("a list carries no texts, so a page of long letters still fits in an answer", async () => {
  const query = "query($account: String!) { box(account: $account, onlyUnseen: false) { items { id text } } }";
  assert.equal(await send("hugin", "read", "data/mail/box/hugin", query, { account: "hugin" }), "BAD_REQUEST");
});

test("nobody signs a letter with another's name", async () => {
  const query = 'mutation { sendLetter(to: "hugin", subject: "x", text: "x", clientMessageId: "x", from: "root") { id } }';
  assert.equal(await send("mimir", "append", "data/mail/box/hugin", query, {}), "BAD_REQUEST");
  assert.equal(await write("mimir", "hugin", {}, "data/mail/box/root"), "BODY_MISMATCH");
});

test("a letter has a reader, a subject and a reasonable size", async () => {
  assert.equal(await write("mimir", "munin"), "NO_SUCH_AGENT");
  assert.equal(await write("mimir", "hugin", { subject: "  " }), "BAD_VALUE");
  assert.equal(await write("mimir", "hugin", { subject: "x".repeat(201) }), "BAD_VALUE");
  assert.equal(await write("mimir", "hugin", { text: "\n" }), "BAD_VALUE");
  assert.equal(await write("mimir", "hugin", { text: "x".repeat(100_001) }), "BAD_VALUE");
});

test("a ban on one box stops the letters to it", async () => {
  office.writeBans([{ banId: "b-1", subject: "mimir", actions: ["append"], resource: "data/mail/box/root", reason: "cisza" }]);
  assert.equal(await write("mimir", "root"), "BANNED");
  assert.equal((await write("hugin", "root")).to, "root");
  office.writeBans([]);
});
