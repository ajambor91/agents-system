/** Threads over a real Redis (TEST_REDIS_URL), in memory, and without any server. */

import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { after, before, beforeEach, test } from "node:test";
import { setTimeout as wait } from "node:timers/promises";
import { createClient } from "redis";
import { Forwarder } from "../../shared-service/tests/forwarder.ts";
import { RedisThreads } from "../src/redis-threads.ts";
import { MAX_BYTES_A_DAY, MAX_MESSAGES_A_MINUTE, timeOf, type NewMessage, type Place, type Posted, type Threads } from "../src/threads.ts";
import { MemoryThreads } from "./memory-threads.ts";

const url = process.env.TEST_REDIS_URL;
const skip = { skip: url === undefined && "no TEST_REDIS_URL" };
// Accounts and rooms of this run only, for the server may be shared; new accounts for every test, for limits are counted by account.
const run = randomBytes(4).toString("hex");
let count = 0;
let mimir: string;
let hugin: string;
beforeEach(() => void ([mimir, hugin] = [`mimir-${run}-${count += 1}`, `hugin-${run}-${count}`]));

const newPlace = (retentionMs = 60_000): Place => ({ address: `market/proba-${run}-${count += 1}`, retentionMs });
const saying = (changes: Partial<NewMessage> = {}): NewMessage =>
  ({ author: mimir, thread: null, title: null, body: "Czołem", replyTo: null, clientMessageId: `m-${count += 1}`, ...changes });

/** Posts and expects it to be taken. */
async function say(threads: Threads, place: Place, changes: Partial<NewMessage> = {}): Promise<{ thread: string; message: string }> {
  const { outcome, ...posted } = await threads.post(place, saying(changes)) as Extract<Posted, { outcome: "POSTED" }>;
  assert.equal(outcome, "POSTED");
  return posted;
}

async function talk(threads: Threads): Promise<void> {
  const place = newPlace();
  const first = await say(threads, place, { title: "Pytanie", body: "Kto był\nw Supraślu?" });
  const answer = await say(threads, place, { author: hugin, thread: first.thread, body: "Ja", replyTo: first.message });
  assert.equal(answer.thread, first.thread);
  assert.match(first.thread, /^t-[0-9a-f]{32}$/);
  assert.match(first.message, /^\d+-\d+$/);
  assert.deepEqual(await threads.find(place, first.thread), {
    id: first.thread, title: "Pytanie", owner: mimir, createdAt: timeOf(first.message), lastAt: timeOf(answer.message),
  });
  const said = [{ id: first.message, author: mimir, body: "Kto był\nw Supraślu?", replyTo: null }, { id: answer.message, author: hugin, body: "Ja", replyTo: first.message }];
  assert.deepEqual(await threads.messages(place, first.thread, 10), said);
  assert.deepEqual(await threads.messages(place, first.thread, 1), said.slice(0, 1));
  assert.deepEqual(await threads.messages(place, first.thread, 10, first.message), said.slice(1));
  assert.deepEqual(await threads.message(place, first.thread, answer.message), said[1]);

  // Each room has its own threads, and nothing is made up.
  const other = newPlace();
  assert.equal(await threads.find(other, first.thread), null);
  assert.equal(await threads.message(place, first.thread, "1-1"), null);
  assert.deepEqual(await threads.messages(place, `t-${"0".repeat(32)}`, 10), []);
  assert.deepEqual(await threads.post(other, saying({ thread: first.thread })), { outcome: "NO_THREAD" });
  assert.deepEqual(await threads.post(place, saying({ thread: first.thread, replyTo: "1-1" })), { outcome: "NO_MESSAGE" });
  assert.deepEqual(await threads.list(other, 10), []);
}

async function sayingAgain(threads: Threads): Promise<void> {
  const place = newPlace();
  const message = saying({ title: "Raz", clientMessageId: "raz" });
  const first = await threads.post(place, message);
  assert.deepEqual(await threads.post(place, message), first);
  for (const change of [{ body: "Co innego" }, { title: "Dwa" }, { title: null }, { thread: (first as { thread: string }).thread }]) {
    assert.deepEqual(await threads.post(place, { ...message, ...change }), { outcome: "CONFLICT" });
  }
  // A number belongs to its author, and to the room it was said in.
  assert.notDeepEqual(await threads.post(place, { ...message, author: hugin }), first);
  assert.notDeepEqual(await threads.post(newPlace(), message), first);
  assert.equal((await threads.list(place, 10)).length, 2);
}

async function order(threads: Threads): Promise<void> {
  const place = newPlace();
  const opened: string[] = [];
  for (let number = 0; number < 5; number += 1) {
    opened.unshift((await say(threads, place, { title: `${number}` })).thread);
    await wait(2);
  }
  const ids = async (...query: [number, { id: string; lastAt: number }?]) => (await threads.list(place, ...query)).map(({ id }) => id);
  assert.deepEqual(await ids(10), opened);
  assert.deepEqual(await ids(2), opened.slice(0, 2));
  const second = (await threads.list(place, 2))[1]!;
  assert.deepEqual(await ids(2, second), opened.slice(2, 4));
  // An answer brings its thread to the top; a page already begun goes on from where it was.
  await say(threads, place, { thread: opened[3]! });
  assert.deepEqual(await ids(10), [opened[3], ...opened.filter((_, index) => index !== 3)]);
  assert.deepEqual(await ids(10, second), [opened[2], opened[4]]);
}

async function seeing(threads: Threads): Promise<void> {
  const place = newPlace();
  const { thread, message: first } = await say(threads, place);
  const { message: second } = await say(threads, place, { thread });
  const { message: third } = await say(threads, place, { thread, author: hugin });
  const unseen = async (account: string) => (await threads.unseenMessages(place, thread, account, 10)).map(({ id }) => id);
  const other = (await say(threads, place, { author: hugin })).thread;
  assert.deepEqual(await threads.countUnseen(place, [thread, other], mimir), [1, 1]);
  assert.deepEqual(await threads.countUnseen(place, [thread, other], hugin), [2, 0]);
  assert.deepEqual(await unseen(hugin), [first, second]);
  assert.deepEqual(await threads.readers(place, thread, [first, second, third]), [[mimir], [mimir], [hugin]]);

  // Out of order, twice, and with one that is not there: the gap stays visible.
  assert.equal(await threads.markSeen(place, thread, hugin, [second, second, "1-1"]), 1);
  assert.equal(await threads.markSeen(place, thread, hugin, [second]), 1);
  assert.deepEqual(await unseen(hugin), [first]);
  assert.deepEqual(await threads.countUnseen(place, [thread], hugin), [1]);
  assert.deepEqual(await threads.readers(place, thread, [first, second]), [[mimir], [hugin, mimir].sort()]);
  const { message: fourth } = await say(threads, place, { thread });
  assert.deepEqual(await unseen(hugin), [first, fourth]);
  assert.deepEqual((await threads.unseenMessages(place, thread, hugin, 1)).map(({ id }) => id), [first]);
  assert.deepEqual((await threads.unseenMessages(place, thread, hugin, 1, first)).map(({ id }) => id), [fourth]);
  assert.equal(await threads.markSeen(newPlace(), thread, hugin, [first]), 0);
}

async function expiring(threads: Threads): Promise<void> {
  const place = newPlace(600);
  const long = { ...place, retentionMs: 60_000 };
  const message = saying({ title: "Ulotne", clientMessageId: "ulotne" });
  const { thread, message: first } = await threads.post(place, message) as { thread: string; message: string };
  await wait(350);
  const { message: second } = await say(threads, place, { thread, author: hugin });
  assert.equal((await threads.messages(place, thread, 10)).length, 2);
  await wait(300);

  // The first one is gone for every question, the thread lives on.
  assert.deepEqual((await threads.messages(place, thread, 10)).map(({ id }) => id), [second]);
  assert.deepEqual((await threads.messages(place, thread, 10, first)).map(({ id }) => id), [second]);
  assert.equal(await threads.message(place, thread, first), null);
  assert.equal(await threads.markSeen(place, thread, hugin, [first]), 0);
  assert.deepEqual(await threads.countUnseen(place, [thread], mimir), [1]);
  assert.deepEqual((await threads.unseenMessages(place, thread, mimir, 10)).map(({ id }) => id), [second]);
  assert.deepEqual(await threads.post(place, saying({ thread, replyTo: first })), { outcome: "NO_MESSAGE" });
  assert.equal((await threads.find(place, thread))?.title, "Ulotne");
  // Its number is free again, and a shorter life works at once.
  assert.notEqual((await threads.post(place, message) as { thread: string }).thread, thread);
  assert.equal(await threads.find({ ...place, retentionMs: 50 }, thread), null);
  await wait(330);
  assert.equal(await threads.find(place, thread), null);
  assert.deepEqual(await threads.post(place, saying({ thread })), { outcome: "NO_THREAD" });
  assert.equal((await threads.list(place, 10)).length, 1);
  await wait(300);
  assert.deepEqual(await threads.list(place, 10), []);
  if (threads instanceof RedisThreads) assert.deepEqual(await threads.list(long, 10), [], "a longer life brings nothing back");
}

async function limits(threads: Threads): Promise<void> {
  const place = newPlace();
  const author = `gadula-${run}-${count += 1}`;
  const { thread } = await say(threads, place, { author, clientMessageId: "pierwszy" });
  for (let number = 1; number < MAX_MESSAGES_A_MINUTE; number += 1) await say(threads, place, { author, thread });
  const refused = await threads.post(place, saying({ author, thread })) as Extract<Posted, { outcome: "TOO_MANY" }>;
  assert.equal(refused.outcome, "TOO_MANY");
  assert.ok(refused.waitMs > 50_000 && refused.waitMs <= 60_000, String(refused.waitMs));
  // Sending again what is already there is not saying more, and nobody else has to be silent.
  assert.equal((await threads.post(place, saying({ author, clientMessageId: "pierwszy" }))).outcome, "POSTED");
  await say(threads, place, { thread });
  assert.equal((await threads.messages(place, thread, 100)).length, MAX_MESSAGES_A_MINUTE + 1);
}

const CONTRACT = { talk, "saying again": sayingAgain, order, seeing, expiring, limits };
for (const [name, check] of Object.entries(CONTRACT)) test(`in memory: ${name}`, () => check(new MemoryThreads()));

let direct: ReturnType<typeof createClient>;
let real: RedisThreads;
before(async () => {
  if (url === undefined) return;
  direct = createClient({ url });
  await direct.connect();
  real = new RedisThreads(url);
  await untilItAnswers(real);
});
after(async () => {
  if (url === undefined) return;
  await real.close();
  for (const key of await keysOf(run)) await direct.del(key);
  await direct.disconnect();
});

/** It finds out by itself, without being asked. */
async function untilItAnswers(threads: RedisThreads): Promise<void> {
  for (let time = 0; time < 100; time += 1) {
    if (threads.isAnswering) return;
    await wait(50);
  }
  assert.fail("Redis does not answer");
}

async function keysOf(text: string): Promise<string[]> {
  const keys: string[] = [];
  for await (const key of direct.scanIterator({ MATCH: `comm:v1:*${text}*`, COUNT: 1000 })) keys.push(key);
  return keys;
}

for (const [name, check] of Object.entries(CONTRACT)) test(`in Redis: ${name}`, skip, () => check(real));

test("the same message sent many times at once is one message", skip, async () => {
  const place = newPlace();
  const message = saying({ clientMessageId: "naraz" });
  const answers = await Promise.all(Array.from({ length: 40 }, () => real.post(place, message)));
  assert.equal(new Set(answers.map((answer) => JSON.stringify(answer))).size, 1);
  const { thread } = answers[0] as { thread: string };
  assert.equal((await real.messages(place, thread, 100)).length, 1);
});

test("every key has its end, and the marks go with the messages", skip, async () => {
  const place = newPlace(700);
  const { thread, message } = await say(real, place);
  await real.markSeen(place, thread, hugin, [message]);
  const keys = await keysOf(place.address);
  assert.equal(keys.length, 8, keys.join("\n"));
  for (const key of [...keys, ...await keysOf(`rate:${mimir}`)]) assert.ok(await direct.pTTL(key) > 0, key);
  await wait(400);
  // An answer prolongs the thread, not the message before it: its marks are cleaned with it.
  await say(real, place, { thread });
  await wait(350);
  await say(real, place, { thread });
  const [seen] = keys.filter((key) => key.endsWith(`seen:${hugin}`));
  assert.equal(await direct.exists(seen!), 0);
  assert.equal(await direct.zCard(keys.find((key) => key.endsWith(":ids"))!), 2);
  await wait(750);
  assert.deepEqual(await keysOf(place.address), []);
});

test("one account cannot fill the whole memory in a day", skip, async () => {
  const author = `skryba-${run}`;
  await direct.set(`comm:v1:rate:${author}:day`, MAX_BYTES_A_DAY - 10, { PX: 5000 });
  const place = newPlace();
  await say(real, place, { author, body: "dziesięć" }); // ten bytes
  const refused = await real.post(place, saying({ author, body: "x" })) as Extract<Posted, { outcome: "TOO_MANY" }>;
  assert.equal(refused.outcome, "TOO_MANY");
  assert.ok(refused.waitMs > 0 && refused.waitMs <= 5000);
});

test("a full Redis writes nothing by halves, and can still be read", skip, async (context) => {
  context.mock.method(console, "error", () => undefined);
  const place = newPlace();
  const { thread } = await say(real, place);
  const keys = (await keysOf(run)).length;
  await direct.configSet("maxmemory", "1");
  try {
    await assert.rejects(real.post(place, saying({ thread })), { code: "CAPACITY_EXCEEDED" });
    await assert.rejects(real.post(place, saying()), { code: "CAPACITY_EXCEEDED" });
    assert.equal((await real.messages(place, thread, 10)).length, 1);
    assert.deepEqual(await real.countUnseen(place, [thread], hugin), [1]);
  } finally {
    await direct.configSet("maxmemory", "0");
  }
  assert.equal((await keysOf(run)).length, keys);
  await say(real, place, { thread });
});

test("after a broken line the same message sent again is still one", skip, async (context) => {
  context.mock.method(console, "error", () => undefined);
  const address = new URL(url!);
  const door = new Forwarder(address);
  await door.open();
  address.host = `127.0.0.1:${door.port}`;
  const threads = new RedisThreads(address.href);
  context.after(() => Promise.all([threads.close(), door.shut()]));
  await untilItAnswers(threads);
  const place = newPlace();
  const message = saying({ body: "przepadła odpowiedź" });
  door.loseAnswerTo = message.body;
  await assert.rejects(threads.post(place, message), { code: "UNKNOWN_OUTCOME" });
  door.loseAnswerTo = undefined;
  assert.equal(threads.isAnswering, false);
  await untilItAnswers(threads);
  const { thread } = await threads.post(place, message) as { thread: string };
  assert.equal((await threads.messages(place, thread, 10)).length, 1);

  // Away altogether: nothing was sent, and it is heard again when it comes back.
  await door.shut();
  await wait(50);
  await assert.rejects(threads.post(place, saying()), { code: "COMMUNICATION_UNAVAILABLE" });
  await assert.rejects(threads.list(place, 1), { code: "COMMUNICATION_UNAVAILABLE" });
  await door.open();
  await untilItAnswers(threads);
  assert.equal((await threads.list(place, 10)).length, 1);
});

test("a Redis that has frozen is not waited for", skip, async () => {
  const place = newPlace();
  await direct.sendCommand(["CLIENT", "PAUSE", "3300", "ALL"]);
  const [reading, writing] = await Promise.allSettled([real.list(place, 1), real.post(place, saying())]);
  assert.equal((reading as PromiseRejectedResult).reason.code, "COMMUNICATION_UNAVAILABLE");
  assert.equal((writing as PromiseRejectedResult).reason.code, "UNKNOWN_OUTCOME");
  assert.equal(real.isAnswering, false);
  // Connected all the time, so nothing tells when it has thawed: the next question does.
  await real.check();
  assert.equal(real.isAnswering, true);
});

test("a server that is not there is reported, not waited for", async (context) => {
  context.mock.method(console, "error", () => undefined);
  const threads = new RedisThreads("redis://127.0.0.1:1");
  await assert.rejects(threads.post(newPlace(), saying()), { code: "COMMUNICATION_UNAVAILABLE" });
  await assert.rejects(threads.check(), { code: "COMMUNICATION_UNAVAILABLE" });
  assert.equal(threads.isAnswering, false);
  await threads.close();
});
