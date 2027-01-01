/** Letters over a real MongoDB (TEST_MONGO_URL), in memory, and without any server. */

import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { after, test } from "node:test";
import { MongoClient } from "mongodb";
import { MongoLetters, type Letter, type Letters } from "../src/letters.ts";
import { Forwarder } from "../../shared-service/tests/forwarder.ts";
import { MemoryLetters } from "./memory-letters.ts";

const url = process.env.TEST_MONGO_URL;
const letter: Letter = { id: "l-1", from: "mimir", to: "hugin", subject: "Pokłon", text: "Czołem", sentAt: 10, seenAt: null };

async function contract(letters: Letters): Promise<void> {
  await letters.send(letter);
  await letters.send({ ...letter, id: "l-2", sentAt: 11 });
  await letters.send({ ...letter, id: "l-3", from: "hugin", to: "mimir", sentAt: 12 });
  await assert.rejects(letters.send({ ...letter, text: "podmiana" }), "a letter is never overwritten");
  const ids = async (...query: Parameters<Letters["list"]>) => (await letters.list(...query)).map(({ id }) => id);
  assert.deepEqual(await ids("to", "hugin", true, 10), ["l-2", "l-1"]);
  assert.deepEqual(await ids("to", "hugin", true, 1), ["l-2"]);
  assert.deepEqual(await ids("from", "hugin", false, 10), ["l-3"]);

  assert.equal(await letters.open("mimir", "l-1", 20), null);
  assert.deepEqual(await letters.open("hugin", "l-1", 20), { ...letter, seenAt: 20 });
  assert.equal((await letters.open("hugin", "l-1", 30))!.seenAt, 20);
  assert.deepEqual(await ids("to", "hugin", true, 10), ["l-2"]);
  assert.deepEqual(await ids("to", "hugin", false, 10), ["l-2", "l-1"]);

  // An operator of the query language in place of a text finds nothing.
  const operator = { $ne: "x" } as unknown as string;
  assert.deepEqual(await ids("to", operator, false, 10), []);
  assert.equal(await letters.open("hugin", operator, 40), null);
}

test("letters in memory keep the contract", () => contract(new MemoryLetters()));

test("letters in MongoDB keep the contract", { skip: url === undefined && "no TEST_MONGO_URL" }, async () => {
  const address = new URL(url!);
  address.pathname = `/letters_test_${randomBytes(4).toString("hex")}`;
  const door = new Forwarder(address);
  await door.open();
  const direct = address.href;
  address.host = `127.0.0.1:${door.port}`;
  const letters = new MongoLetters(address.href);
  after(async () => {
    await letters.close(); // also after a failure: an open connection would keep the process alive
    await door.shut();
    const client = await new MongoClient(direct).connect();
    await client.db().dropDatabase();
    await client.close();
  });
  assert.equal(letters.isAnswering, false);
  await letters.check();
  assert.equal(letters.isAnswering, true);
  await contract(letters);
  door.assertDurable();

  // The line breaks when the letter is already written: "try later" would bring a second one.
  door.loseAnswerTo = "l-lost";
  await assert.rejects(letters.send({ ...letter, id: "l-lost", to: "sindri" }), { code: "UNKNOWN_OUTCOME" });
  door.loseAnswerTo = undefined;
  assert.deepEqual((await letters.list("to", "sindri", false, 10)).map(({ id }) => id), ["l-lost"]);
});

test("a database that was away is heard again, also when it was away at the start", { skip: url === undefined && "no TEST_MONGO_URL" }, async () => {
  const address = new URL(url!);
  const door = new Forwarder(address);
  await door.open();
  await door.shut();
  address.host = `127.0.0.1:${door.port}`;
  const letters = new MongoLetters(address.href);
  after(() => Promise.all([letters.close(), door.shut()]));
  for (let time = 0; time < 2; time += 1) {
    await assert.rejects(letters.check(), { code: "DATABASE_UNAVAILABLE" });
    await door.open();
    await letters.check();
    assert.equal(letters.isAnswering, true);
    await door.shut();
  }
});

test("a server that is not there is reported, not waited for", async () => {
  const letters = new MongoLetters("mongodb://127.0.0.1:1/appdb");
  await assert.rejects(letters.send(letter), { code: "DATABASE_UNAVAILABLE" });
  await letters.close();
});
