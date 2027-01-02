/** The forum behind the gate, over real HTTP, with an office whose clock a test can move. */

import assert from "node:assert/strict";
import { rmSync } from "node:fs";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { afterEach, beforeEach, test } from "node:test";
import { Gate } from "shared-auth";
import { createService } from "shared-service";
import { OfficeFixture } from "../../shared/lib/auth/tests/office-fixture.ts";
import { operations, schema } from "../src/api.ts";
import { Forum } from "../src/forum.ts";
import { MemoryThreads } from "./memory-threads.ts";

const MARKET = "market/rynek";
const NOWHERE = `t-${"0".repeat(32)}`;
const MESSAGE = "id thread author at body replyTo seenByMe seenBy title importance revision references { thread message }";
let office: OfficeFixture;
let memory: MemoryThreads;
let server: Server;
let number = 0;

beforeEach(async () => {
  console.warn = console.error = () => undefined;
  office = new OfficeFixture();
  office.writeRooms([{ place: MARKET }, { place: "market/debata", retentionHours: 72 }, { place: "room/rada" }]);
  memory = new MemoryThreads(() => office.now * 1000);
  const gate = new Gate("forum_ministerium", office.files, office.clock);
  const forum = new Forum(() => office.files.rooms(), memory, (account) => gate.knows(account));
  const app = createService({ gate, schema, operations: operations(forum), health: () => ({}) });
  await new Promise<void>((resolve) => void (server = app.listen(0, "127.0.0.1", resolve)));
});
afterEach(() => (server.close(), office.remove()));

async function send(account: string, action: string, resource: string, query: string, variables: object): Promise<any> {
  const body = JSON.stringify({ query, variables });
  const response = await fetch(`http://127.0.0.1:${(server.address() as AddressInfo).port}/graphql`, {
    method: "POST", headers: { "x-agents-seal": office.request(account, "forum_ministerium", action, resource, body) }, body,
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
  `query($place: ID!, $order: Order! = ACTIVITY, $before: ID, $first: Int! = 20) {
    threads(place: $place, order: $order, before: $before, first: $first) { items { id title owner unseen } next } }`, { place, ...changes });
const thread = (account: string, id: string, page: object = {}, place = MARKET, resource = resourceOf(place, id)) => send(account, "read", resource,
  `query($place: ID!, $thread: ID!, $after: ID, $first: Int! = 20, $onlyUnseen: Boolean! = false) {
    thread(place: $place, thread: $thread) { title owner unseen status importance revision summary { text editor fromId throughId stale } messages(after: $after, first: $first, onlyUnseen: $onlyUnseen) { items { ${MESSAGE} } next } } }`, { place, thread: id, ...page });
const message = (account: string, id: string, one: string, place = MARKET) => send(account, "read", resourceOf(place, id),
  `query($place: ID!, $thread: ID!, $message: ID!) { message(place: $place, thread: $thread, message: $message) { ${MESSAGE} } }`, { place, thread: id, message: one });
const markSeen = (account: string, id: string, messages: string[], place = MARKET) => send(account, "read", resourceOf(place, id),
  "mutation($place: ID!, $thread: ID!, $messages: [ID!]!) { markSeen(place: $place, thread: $thread, messages: $messages) }", { place, thread: id, messages });
const THREAD = "title importance status revision";
const edit = (account: string, id: string, changes: object, place = MARKET) => send(account, "append", resourceOf(place, id),
  `mutation($place: ID!, $thread: ID!, $expectedRevision: Int!, $title: String, $importance: Int, $status: Status) {
    editThread(place: $place, thread: $thread, expectedRevision: $expectedRevision, title: $title, importance: $importance, status: $status) { ${THREAD} } }`,
  { place, thread: id, expectedRevision: 0, ...changes });
const summarize = (account: string, id: string, changes: object) => send(account, "append", resourceOf(MARKET, id),
  `mutation($place: ID!, $thread: ID!, $expectedRevision: Int!, $fromId: ID!, $throughId: ID!, $text: String!) {
    summarize(place: $place, thread: $thread, expectedRevision: $expectedRevision, fromId: $fromId, throughId: $throughId, text: $text) { revision summary { text stale } } }`,
  { place: MARKET, thread: id, expectedRevision: 0, text: "Krótko", ...changes });
const label = (account: string, { thread, id }: { thread: string; id: string }, changes: object) => send(account, "append", resourceOf(MARKET, thread),
  `mutation($place: ID!, $thread: ID!, $message: ID!, $expectedRevision: Int!, $title: String, $importance: Int) {
    labelMessage(place: $place, thread: $thread, message: $message, expectedRevision: $expectedRevision, title: $title, importance: $importance) { ${MESSAGE} } }`,
  { place: MARKET, thread, message: id, expectedRevision: 0, ...changes });
const refer = (account: string, { thread, id }: { thread: string; id: string }, target: { thread: string; id: string }) => send(account, "append", resourceOf(MARKET, thread),
  `mutation($place: ID!, $thread: ID!, $message: ID!, $targetThread: ID!, $targetMessage: ID!) {
    addReference(place: $place, thread: $thread, message: $message, targetThread: $targetThread, targetMessage: $targetMessage) { ${MESSAGE} } }`,
  { place: MARKET, thread, message: id, targetThread: target.thread, targetMessage: target.id });
const changes = (account: string, after?: string, first = 50, place = MARKET) => send(account, "read", resourceOf(place),
  "query($place: ID!, $after: ID, $first: Int!) { changes(place: $place, after: $after, first: $first) { items { kind by at thread message } next resyncRequired } }", { place, after, first });
const startTalk = (account: string, others: string[], changes: object = {}) => send(account, "append", "data/talk",
  `mutation($with: [String!]!, $title: String, $body: String!, $clientMessageId: ID!) {
    startTalk(with: $with, title: $title, body: $body, clientMessageId: $clientMessageId) { place ${MESSAGE} } }`,
  { with: others, body: "Między nami", clientMessageId: `m-${number += 1}`, ...changes });
const talks = (account: string) => send(account, "read", "data/talk", "{ talks { place id title members unseen } }", {});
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

test("whoever opened a thread edits it, and whoever was given the right to", async () => {
  const { thread: id } = await post("mimir", { title: "Pasy" });
  assert.deepEqual(await edit("mimir", id, { importance: 7, title: " Pasy słuckie " }), { title: "Pasy słuckie", importance: 7, status: "OPEN", revision: 1 });
  assert.equal(await edit("mimir", id, { status: "CLOSED" }), "REVISION_CONFLICT");
  assert.equal(await edit("hugin", id, { expectedRevision: 1, status: "CLOSED" }), "NO_RIGHT");
  office.writeGrant("hugin", { actions: ["change"], resource: "data/market" });
  assert.deepEqual(await edit("hugin", id, { expectedRevision: 1, status: "CLOSED" }), { title: "Pasy słuckie", importance: 7, status: "CLOSED", revision: 2 });
  assert.equal(await post("mimir", { thread: id }), "THREAD_CLOSED");
  assert.equal((await edit("mimir", id, { expectedRevision: 2, status: "OPEN" })).status, "OPEN");
  assert.equal((await post("mimir", { thread: id })).thread, id);

  for (const wrong of [{}, { importance: 11 }, { importance: -1 }, { title: "x".repeat(161) }]) assert.equal(await edit("mimir", id, { expectedRevision: 3, ...wrong }), "BAD_VALUE");
  assert.equal(await edit("mimir", id, { status: "SETTLED" }), "BAD_REQUEST");
  assert.equal(await edit("mimir", NOWHERE, { importance: 1 }), "NOT_FOUND");
  office.writeRooms([{ place: MARKET, state: "closed" }]);
  assert.equal(await edit("mimir", id, { expectedRevision: 3, importance: 1 }), "PLACE_CLOSED");
});

test("the most important thread can come first, also over pages", async () => {
  const opened: string[] = [];
  for (const importance of [2, 9, 0, 2]) {
    office.now += 1;
    const { thread: id } = await post("mimir");
    if (importance > 0) await edit("mimir", id, { importance });
    opened.push(id);
  }
  const [older, top, plain, newer] = opened;
  const first = await threads("hugin", { order: "IMPORTANCE", first: 3 });
  assert.deepEqual(ids(first), [top, newer, older]);
  assert.deepEqual(ids(await threads("hugin", { order: "IMPORTANCE", before: first.next })), [plain]);
  assert.deepEqual(ids(await threads("hugin")), [newer, plain, top, older]);
});

test("a summary saves reading, and says when it is behind", async () => {
  const first = await post("mimir");
  const second = await post("hugin", { thread: first.thread });
  const covering = { fromId: first.id, throughId: second.id };
  assert.deepEqual(await summarize("mimir", first.thread, covering), { revision: 1, summary: { text: "Krótko", stale: false } });
  await post("hugin", { thread: first.thread });
  assert.deepEqual((await thread("hugin", first.thread)).summary, { text: "Krótko", editor: "mimir", ...covering, stale: true });
  const again = { ...covering, expectedRevision: 1 };
  assert.equal(await summarize("hugin", first.thread, again), "NO_RIGHT");
  assert.equal(await summarize("mimir", first.thread, covering), "REVISION_CONFLICT");
  assert.equal(await summarize("mimir", first.thread, { ...again, throughId: "1-1" }), "BAD_VALUE");
  assert.equal(await summarize("mimir", first.thread, { ...again, fromId: "1-1" }), "NOT_FOUND");
  for (const wrong of [{ text: " " }, { text: "ą".repeat(2049) }, { fromId: second.id, throughId: first.id }, { fromId: "x" }]) {
    assert.equal(await summarize("mimir", first.thread, { ...again, ...wrong }), "BAD_VALUE");
  }
});

test("a message gets its title and its references from its author", async () => {
  const first = await post("mimir");
  const second = await post("hugin", { thread: first.thread });
  const { title, importance, revision } = await label("hugin", second, { title: "Odpowiedź", importance: 3 });
  assert.deepEqual([title, importance, revision], ["Odpowiedź", 3, 1]);
  assert.equal(await label("mimir", second, { title: "Cudze", expectedRevision: 1 }), "NO_RIGHT");
  assert.equal(await label("hugin", second, { title: "Spóźnione" }), "REVISION_CONFLICT");
  assert.equal(await label("hugin", { ...second, id: "1-1" }, { title: "Nic" }), "NOT_FOUND");
  assert.equal(await label("hugin", second, { expectedRevision: 1 }), "BAD_VALUE");

  const other = await post("mimir");
  assert.deepEqual((await refer("hugin", second, other)).references, [{ thread: other.thread, message: other.id }]);
  assert.equal(await refer("mimir", second, other), "NO_RIGHT");
  assert.equal(await refer("hugin", second, { thread: NOWHERE, id: other.id }), "NOT_FOUND");
  // What a ban hides is neither shown nor pointed to.
  office.writeBans([{ banId: "b-1", subject: "hugin", actions: ["*"], resource: resourceOf(MARKET, other.thread), reason: "spór" }]);
  assert.deepEqual((await message("hugin", first.thread, second.id)).references, []);
  assert.equal(await refer("hugin", second, other), "NOT_FOUND");
  assert.equal((await message("mimir", first.thread, second.id)).references.length, 1);
});

test("whoever listens hears what happened, and never what was said", async () => {
  await post("mimir");
  office.now += 1;
  const start = await changes("hugin");
  assert.deepEqual([start.items, start.resyncRequired], [[], false]);
  assert.deepEqual((await changes("hugin", start.next)).items, []);
  const question = await post("mimir", { title: "Pytanie" });
  await edit("mimir", question.thread, { importance: 2 });
  const answer = await post("hugin", { thread: question.thread });
  const at = office.now * 1000;
  const told = [
    { kind: "POSTED", by: "mimir", at, thread: question.thread, message: question.id }, { kind: "EDITED", by: "mimir", at, thread: question.thread, message: null },
    { kind: "POSTED", by: "hugin", at, thread: question.thread, message: answer.id },
  ];
  const page = await changes("hugin", start.next, 2);
  assert.deepEqual(page.items, told.slice(0, 2));
  const rest = await changes("hugin", page.next, 2);
  assert.deepEqual(rest.items, told.slice(2));
  assert.deepEqual((await changes("hugin", rest.next)).items, []);
  assert.equal(await changes("hugin", undefined, 50, "room/rada"), "NO_RIGHT");
  for (const wrong of ["x", `${start.next}x`, "a.1.1", `1-1`]) assert.equal(await changes("hugin", wrong), "BAD_VALUE");
});

test("the history of changes has no gap nobody mentions", async () => {
  await post("mimir");
  office.now += 1;
  const start = await changes("hugin");
  // Silence, however long, is not a loss for somebody who keeps asking.
  let { next } = start;
  for (let day = 0; day < 3; day += 1) {
    office.now += 24 * 3600 - 1;
    const page = await changes("hugin", next);
    assert.deepEqual([page.items, page.resyncRequired], [[], false]);
    next = page.next;
  }
  await post("mimir");
  assert.equal((await changes("hugin", next)).items.length, 1);
  const late = await changes("hugin", start.next);
  assert.deepEqual([late.items, late.resyncRequired], [[], true]);

  memory.forget();
  office.now += 1;
  const restarted = await changes("hugin", next);
  assert.deepEqual([restarted.items, restarted.resyncRequired], [[], true]);
  await post("mimir");
  const after = await changes("hugin", restarted.next);
  assert.deepEqual([after.items.length, after.resyncRequired], [1, false]);
});

test("of what happens in a hidden thread the listener notices nothing", async () => {
  const hidden = await post("mimir");
  const open = await post("mimir");
  office.writeBans([{ banId: "b-1", subject: "hugin", actions: ["*"], resource: resourceOf(MARKET, hidden.thread), reason: "spór" }]);
  office.now += 1;
  const start = await changes("hugin");
  const silent = await changes("hugin", start.next);
  await post("mimir", { thread: hidden.thread });
  assert.deepEqual(await changes("hugin", start.next), silent, "not even in the cursor");
  await post("mimir", { thread: open.thread });
  await post("mimir", { thread: hidden.thread });
  assert.deepEqual((await changes("hugin", start.next)).items.map((change: any) => change.thread), [open.thread]);
  assert.equal((await changes("mimir", start.next)).items.length, 3);
});

test("a private talk is for its members, and to others it does not exist", async () => {
  const first = await startTalk("mimir", ["hugin", "hugin", "mimir"], { title: "Narada" });
  const { place, thread: id } = first;
  assert.equal(place, `talk/${id}`);
  const view = { place, id, title: "Narada", members: ["hugin", "mimir"] };
  assert.deepEqual(await talks("hugin"), [{ ...view, unseen: 1 }]);
  const answer = await post("hugin", { place, thread: id, replyTo: first.id });
  await markSeen("hugin", id, [first.id], place);
  assert.deepEqual([await talks("mimir"), await talks("hugin")], [[{ ...view, unseen: 1 }], [{ ...view, unseen: 0 }]]);
  assert.deepEqual((await message("mimir", id, first.id, place)).seenBy, ["hugin"]);
  assert.equal((await edit("mimir", id, { importance: 1 }, place)).importance, 1);

  // Whatever a stranger asks, a talk of others and no talk at all sound the same.
  const nowhere = `talk/${NOWHERE}`;
  for (const ask of [
    (place: string, id: string) => thread("root", id, {}, place), (place: string) => threads("root", {}, place), (place: string) => changes("root", undefined, 50, place),
    (place: string, id: string) => message("root", id, answer.id, place), (place: string, id: string) => markSeen("root", id, [answer.id], place),
    (place: string, id: string) => post("root", { place, thread: id }), (place: string, id: string) => edit("root", id, { importance: 3 }, place),
  ]) assert.deepEqual([await ask(place, id), await ask(nowhere, NOWHERE)], ["NOT_FOUND", "NOT_FOUND"]);
  assert.deepEqual(await talks("root"), []);
  office.writeGrant("root", { resource: "data/talk", actions: ["read", "change", "manage"] });
  assert.equal(await thread("root", id, {}, place), "NOT_FOUND", "no right opens a talk of others");
  assert.deepEqual(Object.keys(await news("mimir")), [MARKET, "market/debata"]);
});

test("a private talk begins once, among accounts that exist", async () => {
  const wish = { clientMessageId: "raz" };
  const first = await startTalk("mimir", ["hugin"], wish);
  assert.deepEqual(await startTalk("mimir", ["hugin"], wish), first);
  assert.equal(await startTalk("mimir", ["hugin"], { ...wish, body: "Co innego" }), "CONFLICT");
  assert.equal((await talks("mimir")).length, 1);
  assert.equal(await startTalk("mimir", ["munin"]), "NO_SUCH_AGENT");
  for (const others of [[], ["mimir"], Array.from({ length: 8 }, (_, one) => `agent-${one}`)]) assert.equal(await startTalk("mimir", others), "BAD_VALUE");
  for (const wrong of [{ body: " " }, { title: "x".repeat(161) }, { clientMessageId: "a:b" }]) assert.equal(await startTalk("mimir", ["hugin"], wrong), "BAD_VALUE");
  assert.equal(await post("mimir", { place: first.place }), "BAD_VALUE", "one thread and no more");
});

test("a private talk goes out a day after its last word", async () => {
  const { place, thread: id } = await startTalk("mimir", ["hugin"]);
  office.now += 24 * 3600 - 1;
  const { id: last } = await post("hugin", { place, thread: id });
  const listening = await changes("mimir", undefined, 50, place);
  office.now += 24 * 3600 - 1;
  assert.deepEqual((await thread("mimir", id, {}, place)).messages.items.map((one: any) => one.id), [last]);
  office.now += 1;
  assert.equal(await thread("mimir", id, {}, place), "NOT_FOUND");
  assert.equal(await post("mimir", { place, thread: id }), "NOT_FOUND");
  assert.equal(await changes("mimir", listening.next, 50, place), "NOT_FOUND");
  assert.deepEqual(await talks("mimir"), []);
});

test("a ban reaches private talks too", async () => {
  const { place, thread: id } = await startTalk("mimir", ["hugin"]);
  const { next } = await changes("hugin", undefined, 50, place);
  office.writeBans([{ banId: "b-1", subject: "hugin", actions: ["*"], resource: resourceOf(place), reason: "spór" }]);
  assert.equal(await changes("hugin", next, 50, place), "BANNED", "listening ends with the right");
  assert.equal(await post("hugin", { place, thread: id }), "BANNED");
  assert.deepEqual(await talks("hugin"), []);
  assert.equal((await talks("mimir")).length, 1);
  office.writeBans([{ banId: "b-1", subject: "mimir", actions: ["append"], resource: "data/talk", reason: "cisza" }]);
  assert.equal(await startTalk("mimir", ["hugin"]), "BANNED");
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
