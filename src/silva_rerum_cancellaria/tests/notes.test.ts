/** Notes over a real MongoDB (TEST_MONGO_URL), and in memory. */

import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { test } from "node:test";
import { MongoClient } from "mongodb";
import type { Content, Note } from "shared-memory";
import { disposableMongo, needsMongo } from "../../shared/lib/mongo/tests/disposable.ts";
import { MongoNotes, type Notes } from "../src/notes.ts";
import { MemoryNotes } from "./memory-notes.ts";

const content: Content = { domain: "journal", title: "Zegar stanął", text: "Sprężyna pękła.", people: ["Hugin"], topics: [], fields: [{ name: "stan", value: "szkic" }], corrects: [], replaces: [], disputes: [], closes: [] };
const seal = { kid: "k", payload: "p", signature: "s" };
const note = (id: number, changes: Partial<Content> = {}, messageId = `m-${id}`): Note => ({ id, messageId, at: 100 + id, content: { ...content, ...changes }, seal });
const head = ({ id, at, content: { text, people, topics, fields, ...rest } }: Note) => ({ id, at, content: rest });

async function contract(notes: Notes, mimir: string, hugin: string): Promise<void> {
  assert.equal(await notes.last(mimir), 0);
  assert.equal(await notes.find(mimir, 1), null);
  assert.deepEqual([await notes.list(mimir, undefined, 10, 10), await notes.about(mimir, [1]), await notes.count(mimir)], [[], [], []]);

  const written = [note(1), note(2, { domain: "habits", replaces: [1] }), note(3, { corrects: [1], disputes: [2] }), note(4, { closes: [3, 1] })];
  for (const one of written) assert.deepEqual(await notes.add(mimir, one), one);
  assert.equal(await notes.last(mimir), 4);
  assert.deepEqual(await notes.find(mimir, 2), written[1]);
  // The signature covers the fields in their order, so the order has to come back too.
  assert.equal(JSON.stringify((await notes.find(mimir, 2))!.content), JSON.stringify(written[1]!.content));

  // Under a message number already used nothing changes, whatever number the note itself has; and no two notes have one number.
  assert.deepEqual(await notes.add(mimir, note(5, { text: "podmiana" }, "m-1")), written[0]);
  assert.deepEqual(await notes.add(mimir, note(1, { text: "podmiana" }, "m-1")), written[0]);
  assert.equal(await notes.add(mimir, note(4, {}, "inny")), null);
  assert.equal(await notes.last(mimir), 4);

  const ids = async (...query: Parameters<Notes["list"]>) => (await notes.list(...query)).map(({ id }) => id);
  assert.deepEqual(await ids(mimir, undefined, 10, 10), [4, 3, 2, 1]);
  assert.deepEqual(await ids(mimir, undefined, 4, 2), [3, 2]);
  assert.deepEqual(await ids(mimir, "journal", 4, 10), [3, 1]);
  assert.deepEqual((await notes.list(mimir, "habits", 10, 10)), [head(written[1]!)], "a list carries no text");
  assert.deepEqual(await notes.about(mimir, [1]), [written[1]!, written[2]!, written[3]!].map(head));
  assert.deepEqual((await notes.about(mimir, [2, 4])).map(({ id }) => id), [3]);
  assert.deepEqual((await notes.count(mimir)).sort((one, other) => one.domain < other.domain ? -1 : 1),
    [{ domain: "habits", notes: 1, last: 2 }, { domain: "journal", notes: 3, last: 4 }]);

  assert.deepEqual(await notes.following(mimir, 1, 2), written.slice(1, 3));
  assert.deepEqual(await notes.following(mimir, 4, 2), []);

  // Another agent has numbers and message numbers of its own, and sees nothing of the first one.
  assert.equal(await notes.last(hugin), 0);
  assert.equal(await notes.find(hugin, 1), null);

  // Many at once, in a memory that does not exist yet: every number is taken once, and nobody hears that a note is kept when it is not.
  const answers = await Promise.all(Array.from({ length: 20 }, (_, number) => notes.add(hugin, note(1 + number % 2, {}, `r-${number}`))));
  const kept = answers.filter((answer) => answer !== null);
  assert.deepEqual(kept.map(({ id }) => id).sort(), [1, 2]);
  for (const one of kept) assert.deepEqual(await notes.find(hugin, one.id), one);

  // An operator of the query language in place of a value finds nothing.
  const operator = { $gt: 0 } as unknown as number;
  await assert.doesNotReject(async () => assert.equal(await notes.find(mimir, operator), null));
}

test("notes in memory keep the contract", () => contract(new MemoryNotes(), "mimir", "hugin"));

test("notes in MongoDB keep the contract", needsMongo, async (context) => {
  const { mongo, door } = await disposableMongo(context);
  // Databases of their own, which disposableMongo does not know about.
  const [mimir, hugin] = ["a", "b"].map((letter) => `test_${letter}${randomBytes(4).toString("hex")}`) as [string, string];
  const direct = await new MongoClient(process.env.TEST_MONGO_URL!).connect();
  context.after(async () => {
    for (const account of [mimir, hugin]) await direct.db(`agent_${account}`).dropDatabase();
    await direct.close();
  });
  const notes = new MongoNotes(mongo);
  await contract(notes, mimir, hugin);
  door.assertDurable();

  // The line breaks when the note is already written. Sent again under its message number, it is still one note.
  const lost = note(5, {}, "m-lost");
  door.loseAnswerTo = "insert\0\x06\0\0\0notes";
  await assert.rejects(notes.add(mimir, lost), { code: "UNKNOWN_OUTCOME" });
  door.loseAnswerTo = undefined;
  assert.deepEqual(await notes.add(mimir, { ...lost, id: 6, at: 999 }), lost);
  assert.equal(await notes.last(mimir), 5);

  await door.shut();
  await assert.rejects(notes.add(mimir, note(6)), { code: "DATABASE_UNAVAILABLE" });
  await door.open();
  assert.equal(await notes.last(mimir), 5, "what was called unwritten is not there");
});
