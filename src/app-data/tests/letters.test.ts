/** Letters over a real MongoDB (TEST_MONGO_URL), in memory, and without any server. */

import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { after, test } from "node:test";
import { MongoClient } from "mongodb";
import { MongoLetters, type Letter, type LetterHead, type Letters } from "../src/letters.ts";
import { Mongo } from "../src/mongo.ts";
import { Forwarder } from "../../shared/lib/service/tests/forwarder.ts";
import { MemoryLetters } from "./memory-letters.ts";

const url = process.env.TEST_MONGO_URL;
const letter: Letter = { id: "l-1", from: "mimir", to: "hugin", subject: "Pokłon", text: "Czołem", sentAt: 10, seenAt: null };

async function contract(letters: Letters): Promise<void> {
  assert.deepEqual(await letters.send(letter), letter);
  await letters.send({ ...letter, id: "l-2", sentAt: 11 });
  await letters.send({ ...letter, id: "l-3", from: "hugin", to: "mimir", sentAt: 12 });
  // Under a number already taken nothing changes, and the answer is what lies there.
  assert.deepEqual(await letters.send({ ...letter, to: "mimir", text: "podmiana", sentAt: 13 }), letter);
  const ids = async (...query: Parameters<Letters["list"]>) => (await letters.list(...query)).map(({ id }) => id);
  assert.deepEqual(await ids("to", "hugin", true, 10), ["l-2", "l-1"]);
  assert.deepEqual(await ids("to", "hugin", true, 1), ["l-2"]);
  assert.deepEqual(await ids("from", "hugin", false, 10), ["l-3"]);
  const { text, ...head } = letter;
  assert.deepEqual((await letters.list("to", "hugin", false, 10))[1], head, "a list carries no text");

  // Only the two whom it concerns find a letter, and finding it changes nothing.
  assert.equal(await letters.find("to", "mimir", "l-1"), null);
  assert.equal(await letters.find("from", "hugin", "l-1"), null);
  assert.deepEqual(await letters.find("to", "hugin", "l-1"), letter);
  assert.deepEqual(await letters.find("from", "mimir", "l-1"), letter);

  assert.equal(await letters.markSeen("mimir", "l-1", 20), false);
  assert.equal(await letters.markSeen("hugin", "l-1", 20), true);
  assert.equal(await letters.markSeen("hugin", "l-1", 30), true);
  assert.deepEqual(await letters.find("to", "hugin", "l-1"), { ...letter, seenAt: 20 });
  assert.deepEqual(await ids("to", "hugin", true, 10), ["l-2"]);
  assert.deepEqual(await ids("to", "hugin", false, 10), ["l-2", "l-1"]);

  // Letters of one second have their order too, so no page repeats or skips any.
  for (const id of ["l-5", "l-4", "l-6"]) await letters.send({ ...letter, id, from: "sindri", sentAt: 11 });
  const walked: string[] = [];
  for (let last: LetterHead | undefined; (last = (await letters.list("to", "hugin", false, 1, last))[0]) !== undefined; ) walked.push(last.id);
  assert.deepEqual(walked, ["l-6", "l-5", "l-4", "l-2", "l-1"]);

  // Many at once: one is kept, and all hear of that one.
  const answers = await Promise.all(Array.from({ length: 20 }, (_, number) => letters.send({ ...letter, id: "l-race", to: "munin", text: `${number}` })));
  assert.equal(new Set(answers.map((answer) => answer.text)).size, 1);
  assert.deepEqual(await ids("to", "munin", false, 30), ["l-race"]);

  // An operator of the query language in place of a text finds nothing.
  const operator = { $ne: "x" } as unknown as string;
  assert.deepEqual(await ids("to", operator, false, 10), []);
  assert.equal(await letters.find("to", "hugin", operator), null);
  assert.equal(await letters.markSeen("hugin", operator, 40), false);
}

test("letters in memory keep the contract", () => contract(new MemoryLetters()));

test("letters in MongoDB keep the contract", { skip: url === undefined && "no TEST_MONGO_URL" }, async () => {
  const address = new URL(url!);
  address.pathname = `/letters_test_${randomBytes(4).toString("hex")}`;
  const door = new Forwarder(address);
  await door.open();
  const direct = address.href;
  address.host = `127.0.0.1:${door.port}`;
  const mongo = new Mongo(address.href);
  const letters = new MongoLetters(mongo);
  after(async () => {
    await mongo.close(); // also after a failure: an open connection would keep the process alive
    await door.shut();
    const client = await new MongoClient(direct).connect();
    await client.db().dropDatabase();
    await client.close();
  });
  assert.equal(mongo.isAnswering, false);
  await mongo.check();
  assert.equal(mongo.isAnswering, true);
  await contract(letters);
  door.assertDurable();

  // The line breaks when the letter is already written. Sent again under its number, it is still one letter.
  const lost = { ...letter, id: "l-lost", to: "sindri" };
  door.loseAnswerTo = lost.id;
  await assert.rejects(letters.send(lost), { code: "UNKNOWN_OUTCOME" });
  door.loseAnswerTo = undefined;
  assert.deepEqual(await letters.send({ ...lost, sentAt: 99 }), lost);
  assert.deepEqual((await letters.list("to", "sindri", false, 10)).map(({ id }) => id), [lost.id]);
});

test("a database that was away is heard again, also when it was away at the start", { skip: url === undefined && "no TEST_MONGO_URL" }, async () => {
  const address = new URL(url!);
  const door = new Forwarder(address);
  await door.open();
  await door.shut();
  address.host = `127.0.0.1:${door.port}`;
  const mongo = new Mongo(address.href);
  new MongoLetters(mongo); // it has indexes, which are made on the first good connection
  after(() => Promise.all([mongo.close(), door.shut()]));
  for (let time = 0; time < 2; time += 1) {
    await assert.rejects(mongo.check(), { code: "DATABASE_UNAVAILABLE" });
    await door.open();
    await mongo.check();
    assert.equal(mongo.isAnswering, true);
    await door.shut();
  }
});

test("a server that is not there is reported, not waited for", async () => {
  const mongo = new Mongo("mongodb://127.0.0.1:1/appdb");
  await assert.rejects(new MongoLetters(mongo).send(letter), { code: "DATABASE_UNAVAILABLE" });
  await mongo.close();
});
