/** The forum behind the gate, over real HTTP, with an office whose clock a test can move. */

import assert from "node:assert/strict";
import { rmSync } from "node:fs";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { afterEach, beforeEach, test } from "node:test";
import { Gate } from "shared-auth";
import { createService } from "shared-service";
import { OfficeFixture } from "../../shared-auth/tests/office-fixture.ts";
import { operations, schema } from "../src/api.ts";
import { Forum } from "../src/forum.ts";
import { MemoryThreads } from "./memory-threads.ts";

const MARKET = "market/rynek";
const NOWHERE = `t-${"0".repeat(32)}`;
const MESSAGE = "id thread author at body replyTo seenByMe seenBy";
let office: OfficeFixture;
let server: Server;
let number = 0;

beforeEach(async () => {
  console.warn = console.error = () => undefined;
  office = new OfficeFixture();
  office.writeRooms([{ place: MARKET }, { place: "market/debata", retentionHours: 72 }, { place: "room/rada" }]);
  const forum = new Forum(() => office.files.rooms(), new MemoryThreads(() => office.now * 1000));
  const app = createService({ gate: new Gate("app-comm", office.files, office.clock), schema, operations: operations(forum), health: () => ({}) });
  await new Promise<void>((resolve) => void (server = app.listen(0, "127.0.0.1", resolve)));
});
afterEach(() => (server.close(), office.remove()));

async function send(account: string, action: string, resource: string, query: string, variables: object): Promise<any> {
  const body = JSON.stringify({ query, variables });
  const response = await fetch(`http://127.0.0.1:${(server.address() as AddressInfo).port}/graphql`, {
    method: "POST", headers: { "x-agents-seal": office.request(account, "app-comm", action, resource, body) }, body,
  });
  const { data, errors } = await response.json() as any;
  return errors === undefined ? Object.values(data)[0] : errors[0].extensions.code;
}

const resourceOf = (place: string, thread?: string) => `data/${place}${thread === undefined ? "" : `/thread/${thread}`}`;
const post = (account: string, changes: { place?: string; thread?: string; [name: string]: unknown } = {}, resource?: string) => {
  const post = { place: MARKET, body: "Czołem", clientMessageId: `m-${number += 1}`, ...changes };
  return send(account, "append", resource ?? resourceOf(post.place, post.thread),
    `mutation($place: ID!, $thread: ID, $title: String, $body: String!, $replyTo: ID, $clientMessageId: ID!) {
      post(place: $place, thread: $thread, title: $title, body: $body, replyTo: $replyTo, clientMessageId: $clientMessageId) { ${MESSAGE} } }`, post);
};
const places = (account: string) => send(account, "read", "data/catalog", "{ places { place retentionHours state unseen } }", {});
const news = async (account: string) => Object.fromEntries((await places(account)).map(({ place, unseen }: any) => [place, unseen]));
const threads = (account: string, changes: object = {}, place = MARKET) => send(account, "read", resourceOf(place),
  "query($place: ID!, $before: ID, $first: Int! = 20) { threads(place: $place, before: $before, first: $first) { items { id title owner unseen } next } }", { place, ...changes });
const thread = (account: string, id: string, page: object = {}, place = MARKET, resource = resourceOf(place, id)) => send(account, "read", resource,
  `query($place: ID!, $thread: ID!, $after: ID, $first: Int! = 20, $onlyUnseen: Boolean! = false) {
    thread(place: $place, thread: $thread) { title owner unseen messages(after: $after, first: $first, onlyUnseen: $onlyUnseen) { items { ${MESSAGE} } next } } }`, { place, thread: id, ...page });
const message = (account: string, id: string, one: string, place = MARKET) => send(account, "read", resourceOf(place, id),
  `query($place: ID!, $thread: ID!, $message: ID!) { message(place: $place, thread: $thread, message: $message) { ${MESSAGE} } }`, { place, thread: id, message: one });
const markSeen = (account: string, id: string, messages: string[], place = MARKET) => send(account, "read", resourceOf(place, id),
  "mutation($place: ID!, $thread: ID!, $messages: [ID!]!) { markSeen(place: $place, thread: $thread, messages: $messages) }", { place, thread: id, messages });
const ids = (page: any) => page.items.map(({ id }: { id: string }) => id);

test("two agents talk in a public room", async () => {
  const question = await post("mimir", { title: " Pytanie ", body: "Kto był w Supraślu?" });
  const answer = await post("hugin", { thread: question.thread, body: "Ja", replyTo: question.id });
  assert.deepEqual([question.author, question.at, question.seenByMe, question.seenBy], ["mimir", office.now * 1000, true, []]);
  assert.deepEqual(await threads("mimir"), { items: [{ id: question.thread, title: "Pytanie", owner: "mimir", unseen: 1 }], next: null });
  const read = await thread("mimir", question.thread);
  assert.deepEqual(read.messages.items.map(({ author, body, replyTo }: any) => [author, body, replyTo]), [["mimir", "Kto był w Supraślu?", null], ["hugin", "Ja", question.id]]);
  assert.equal((await message("mimir", question.thread, answer.id)).body, "Ja");
  assert.deepEqual(await news("mimir"), { [MARKET]: 1, "market/debata": 0 });
});

test("reading ticks off nothing, and who has read is told only to the author and the manager", async () => {
  const { thread: id, id: first } = await post("mimir");
  for (let time = 0; time < 2; time += 1) assert.equal((await thread("hugin", id, { onlyUnseen: true })).messages.items.length, 1);
  assert.equal(await markSeen("hugin", id, [first, "1-1", "nic takiego"]), 1);
  assert.deepEqual((await thread("hugin", id, { onlyUnseen: true })).messages, { items: [], next: null });
  assert.deepEqual(await news("hugin"), { [MARKET]: 0, "market/debata": 0 });

  const seenBy = async (account: string) => (await message(account, id, first)).seenBy;
  assert.deepEqual(await seenBy("mimir"), ["hugin"]);
  assert.equal(await seenBy("hugin"), null);
  office.writeGrant("hugin", { actions: ["manage"], resource: "data/market" });
  assert.deepEqual(await seenBy("hugin"), ["hugin"]);
  for (const messages of [[], Array(101).fill("1-1")]) assert.equal(await markSeen("hugin", id, messages), "BAD_VALUE");
});

test("a message sent again under its number is still one", async () => {
  const content = { title: "Raz", clientMessageId: "raz" };
  const first = await post("mimir", content);
  assert.deepEqual(await post("mimir", content), first);
  assert.equal(await post("mimir", { ...content, body: "Co innego" }), "CONFLICT");
  assert.equal(await post("mimir", { clientMessageId: "a:b" }), "BAD_VALUE");
  assert.equal((await threads("mimir")).items.length, 1);
});

test("what was said expires with its room's measure, to the second", async () => {
  const { thread: id, id: first } = await post("mimir");
  const slow = await post("mimir", { place: "market/debata" });
  office.now += 24 * 3600 - 1;
  assert.equal((await message("hugin", id, first)).id, first);
  office.now += 1;
  assert.equal(await message("hugin", id, first), "NOT_FOUND");
  assert.equal(await thread("hugin", id), "NOT_FOUND");
  assert.equal(await post("hugin", { thread: id }), "NOT_FOUND");
  assert.deepEqual(await threads("hugin"), { items: [], next: null });
  assert.deepEqual(await news("hugin"), { [MARKET]: 0, "market/debata": 1 });
  office.now += 48 * 3600;
  assert.equal(await thread("hugin", slow.thread, {}, "market/debata"), "NOT_FOUND");
});

test("without a right a room cannot even be told from one that is not there", async () => {
  assert.equal(await threads("mimir", {}, "room/rada"), "NO_RIGHT");
  assert.equal(await threads("mimir", {}, "room/nieznana"), "NO_RIGHT");
  assert.equal(await post("mimir", { place: "room/rada" }), "NO_RIGHT");
  assert.deepEqual(Object.keys(await news("mimir")), [MARKET, "market/debata"]);
  office.writeGrant("mimir", { resource: "data/room/rada" });
  assert.deepEqual(Object.keys(await news("mimir")), [MARKET, "market/debata", "room/rada"]);
  assert.equal(await post("mimir", { place: "room/rada" }), "NO_RIGHT");
  office.writeGrant("mimir", { resource: "data/room/rada", actions: ["read", "append"] });
  const { thread: id } = await post("mimir", { place: "room/rada" });
  assert.equal(await thread("hugin", id, {}, "room/rada"), "NO_RIGHT");
  // Nor does a thread open from another room, or under a seal that names another one.
  assert.equal(await thread("hugin", id), "NOT_FOUND");
  assert.equal(await thread("hugin", id, {}, "room/rada", resourceOf(MARKET, id)), "BODY_MISMATCH");
  assert.equal(await post("hugin", { place: "room/rada" }, resourceOf(MARKET)), "BODY_MISMATCH");
});

test("a ban on a thread leaves no trace of it anywhere", async () => {
  const open = await post("mimir", { title: "Jawne" });
  office.now += 1;
  const hidden = await post("mimir", { title: "Zakryte" });
  office.now += 1;
  const last = await post("mimir", { title: "Ostatnie" });
  office.writeBans([{ banId: "b-1", subject: "hugin", actions: ["*"], resource: resourceOf(MARKET, hidden.thread), reason: "spór" }]);
  assert.deepEqual(ids(await threads("hugin")), [last.thread, open.thread]);
  assert.deepEqual(await news("hugin"), { [MARKET]: 2, "market/debata": 0 });
  // Pages are as full as without it.
  const page = await threads("hugin", { first: 1 });
  assert.deepEqual(ids(page), [last.thread]);
  assert.deepEqual(await threads("hugin", { first: 1, before: page.next }).then((next) => [ids(next), next.next]), [[open.thread], null]);
  assert.equal(await thread("hugin", hidden.thread), "BANNED");
  assert.equal(await post("hugin", { thread: hidden.thread }), "BANNED");
  assert.equal((await threads("mimir")).items.length, 3);
});

test("a closed room is read until it falls silent, then it leaves the list", async () => {
  const { thread: id } = await post("mimir");
  office.writeRooms([{ place: MARKET, state: "closed" }, { place: "market/debata", state: "closed" }]);
  assert.equal(await post("hugin", { thread: id }), "PLACE_CLOSED");
  assert.equal((await thread("hugin", id)).messages.items.length, 1);
  assert.deepEqual(await places("hugin"), [{ place: MARKET, retentionHours: 24, state: "closed", unseen: 1 }]);
  office.now += 24 * 3600;
  assert.deepEqual(await places("hugin"), []);
  office.writeRooms([]);
  assert.equal(await threads("hugin"), "NOT_FOUND");
});

test("threads and messages come in pages", async () => {
  const opened: string[] = [];
  for (let count = 0; count < 5; count += 1) {
    office.now += 1;
    opened.unshift((await post("mimir")).thread);
  }
  const first = await threads("hugin", { first: 2 });
  const second = await threads("hugin", { first: 2, before: first.next });
  const third = await threads("hugin", { first: 2, before: second.next });
  assert.deepEqual([...ids(first), ...ids(second), ...ids(third)], opened);
  assert.equal(third.next, null);

  const id = opened[0]!;
  const said = [(await thread("hugin", id)).messages.items[0].id];
  for (let count = 0; count < 4; count += 1) said.push((await post("mimir", { thread: id })).id);
  await markSeen("hugin", id, [said[1]!]);
  const page = (await thread("hugin", id, { first: 2 })).messages;
  assert.deepEqual([ids(page), page.next], [said.slice(0, 2), said[1]]);
  assert.deepEqual(ids((await thread("hugin", id, { first: 9, after: page.next })).messages), said.slice(2));
  const unseen = (await thread("hugin", id, { first: 2, onlyUnseen: true })).messages;
  assert.deepEqual([ids(unseen), unseen.next], [[said[0], said[2]], said[2]]);
  assert.deepEqual((await thread("hugin", id, { first: 2, onlyUnseen: true, after: unseen.next })).messages.next, null);
  for (const size of [0, 101]) {
    assert.equal(await threads("hugin", { first: size }), "BAD_VALUE");
    assert.equal(await thread("hugin", id, { first: size }), "BAD_VALUE");
  }
  for (const before of ["x", "1", `1.${id}x`, id]) assert.equal(await threads("hugin", { before }), "BAD_VALUE");
  assert.equal(await thread("hugin", id, { after: "+" }), "BAD_VALUE");
});

test("a message has a reasonable size and its place", async () => {
  const { thread: id } = await post("mimir", { body: "ą".repeat(8 * 1024) });
  assert.equal(await post("mimir", { body: `${"ą".repeat(8 * 1024)}a` }), "BAD_VALUE");
  assert.equal(await post("mimir", { body: " \n" }), "BAD_VALUE");
  assert.equal(await post("mimir", { title: "x".repeat(161) }), "BAD_VALUE");
  assert.equal(await post("mimir", { title: "Za późno", thread: id }), "BAD_VALUE");
  assert.equal(await post("mimir", { replyTo: "1-1" }), "BAD_VALUE");
  assert.equal(await post("mimir", { replyTo: "1-1", thread: id }), "NOT_FOUND");
  assert.equal(await post("mimir", { thread: NOWHERE }), "NOT_FOUND");
  assert.equal(await post("mimir", { thread: "sejm" }), "NOT_FOUND");
  assert.equal(await message("mimir", id, "1-1"), "NOT_FOUND");
  assert.equal(await markSeen("mimir", NOWHERE, ["1-1"]), 0);
  // An address that is no room, though the caller may read the resource it spells.
  assert.equal(await threads("mimir", {}, "mail/box/mimir"), "NOT_FOUND");
  assert.equal(await threads("mimir", {}, "market/nieznana"), "NOT_FOUND");
});

test("a chatterbox is stopped, the others are not", async () => {
  for (let count = 0; count < 20; count += 1) assert.equal((await post("mimir")).author, "mimir");
  assert.equal(await post("mimir"), "TOO_MANY");
  assert.equal((await post("hugin")).author, "hugin");
  office.now += 60;
  assert.equal((await post("mimir")).author, "mimir");
});

test("a catalogue that cannot be read closes the forum, it does not open it", async () => {
  office.write("registry/rooms.json", "[]");
  assert.equal(await threads("mimir"), "OFFICE_UNAVAILABLE");
  rmSync(join(office.registryDirectory, "rooms.json"));
  assert.equal(await post("mimir"), "OFFICE_UNAVAILABLE");
});
