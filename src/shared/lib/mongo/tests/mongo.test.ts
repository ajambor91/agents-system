/** The connection over a real MongoDB (TEST_MONGO_URL), and without any. */

import assert from "node:assert/strict";
import { test } from "node:test";
import { isDuplicate, Mongo, olderThan } from "../src/index.ts";
import { disposableMongo, needsMongo } from "./disposable.ts";

test("a database that was away is heard again, also when it was away at the start", needsMongo, async (context) => {
  const { mongo, door } = await disposableMongo(context);
  const collection = mongo.collection("things", { at: -1, _id: -1 });
  await door.shut();
  for (let time = 0; time < 2; time += 1) {
    await assert.rejects(mongo.check(), { code: "DATABASE_UNAVAILABLE", message: "cisza" });
    assert.equal(mongo.isAnswering, false);
    await door.open();
    await mongo.check();
    assert.equal(mongo.isAnswering, true);
    if (time === 0) await door.shut();
  }
  // The index that could not be made at the start has been made since.
  assert.deepEqual((await mongo.ask(() => collection.indexes())).map(({ key }) => key), [{ _id: 1 }, { at: -1, _id: -1 }]);
});

test("a confirmed change is in the journal, and one whose answer is lost is not called undone", needsMongo, async (context) => {
  const { mongo, door } = await disposableMongo(context);
  const things = mongo.collection("things");
  const add = (id: string, at: number) => mongo.change(async () => void (await things.insertOne({ _id: id as any, at })));
  for (const [id, at] of [["a", 1], ["b", 2], ["c", 2], ["d", 3]] as const) await add(id, at);
  door.assertDurable();
  const ids = async (last?: { id: string; at: number }) =>
    (await mongo.ask(() => things.find(olderThan("at", last)).sort({ at: -1, _id: -1 }).toArray())).map(({ _id }) => _id);
  assert.deepEqual([await ids(), await ids({ id: "c", at: 2 })], [["d", "c", "b", "a"], ["b", "a"]]);

  await assert.rejects(add("a", 9), (error) => isDuplicate(error));
  door.loseAnswerTo = "lost";
  await assert.rejects(add("lost", 9), { code: "UNKNOWN_OUTCOME" });
  door.loseAnswerTo = undefined;
  assert.equal((await ids())[0], "lost");
});

test("a server that is not there is reported, not waited for", async () => {
  const mongo = new Mongo("mongodb://127.0.0.1:1/nowhere", "cisza");
  await assert.rejects(mongo.change(async () => undefined), { code: "DATABASE_UNAVAILABLE" });
  assert.equal(mongo.isAnswering, false);
  await mongo.close();
});
