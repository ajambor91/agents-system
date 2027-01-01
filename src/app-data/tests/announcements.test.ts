/** Announcements over a real MongoDB (TEST_MONGO_URL), in memory, and behind the gate over real HTTP. */

import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import type { AddressInfo } from "node:net";
import { test } from "node:test";
import { MongoClient } from "mongodb";
import { Gate } from "shared-auth";
import { createService } from "shared-service";
import { OfficeFixture } from "../../shared/lib/auth/tests/office-fixture.ts";
import { Forwarder } from "../../shared/lib/service/tests/forwarder.ts";
import { MongoAnnouncements, type AnnouncementHead, type Announcements } from "../src/announcements.ts";
import { operations, schema } from "../src/api.ts";
import { Mongo } from "../src/mongo.ts";
import { MemoryAnnouncements } from "./memory-announcements.ts";
import { MemoryLetters } from "./memory-letters.ts";

const url = process.env.TEST_MONGO_URL;
const notice = { id: "root:1", author: "root", at: 10, title: "Przerwa", text: "Jutro\nnic nie działa" };

async function contract(announcements: Announcements): Promise<void> {
  const kept = { ...notice, withdrawnAt: null, seenByMe: true };
  assert.deepEqual(await announcements.add(notice), kept);
  // Under a number already taken nothing changes, and the answer is what lies there.
  assert.deepEqual(await announcements.add({ ...notice, text: "podmiana", at: 99 }), kept);
  for (const [id, at] of [["root:3", 11], ["root:2", 11], ["mimir:4", 12]] as const) await announcements.add({ ...notice, id, at, author: id.split(":")[0]! });
  const ids = async (...query: Parameters<Announcements["list"]>) => (await announcements.list(...query)).map(({ id }) => id);
  assert.deepEqual(await ids("hugin", true, 10), ["mimir:4", "root:3", "root:2", "root:1"]);
  assert.deepEqual(await ids("mimir", true, 10), ["root:3", "root:2", "root:1"], "the author knows it already");
  const { text, ...head } = kept;
  assert.deepEqual((await announcements.list("hugin", false, 10))[3], { ...head, seenByMe: false }, "a list carries no text");

  // Each account ticks off for itself, out of order, and as often as it likes.
  assert.equal(await announcements.markSeen("hugin", "root:3"), true);
  assert.equal(await announcements.markSeen("hugin", "root:3"), true);
  assert.equal(await announcements.markSeen("hugin", "root:9"), false);
  assert.deepEqual(await ids("hugin", true, 10), ["mimir:4", "root:2", "root:1"]);
  assert.deepEqual(await ids("sindri", true, 10), ["mimir:4", "root:3", "root:2", "root:1"]);
  assert.deepEqual([(await announcements.find("hugin", "root:3"))!.seenByMe, (await announcements.find("sindri", "root:3"))!.seenByMe], [true, false]);

  // A withdrawn one stays in the book with its first date, and waits for nobody.
  assert.equal(await announcements.withdraw("root:2", 20), true);
  assert.equal(await announcements.withdraw("root:2", 30), true);
  assert.equal(await announcements.withdraw("root:9", 20), false);
  assert.deepEqual(await announcements.find("sindri", "root:2"), { ...notice, id: "root:2", at: 11, withdrawnAt: 20, seenByMe: false });
  assert.deepEqual(await ids("sindri", true, 10), ["mimir:4", "root:3", "root:1"]);
  assert.equal(await announcements.find("hugin", "root:9"), null);

  const walked: string[] = [];
  for (let last: AnnouncementHead | undefined; (last = (await announcements.list("hugin", false, 1, last))[0]) !== undefined; ) walked.push(last.id);
  assert.deepEqual(walked, ["mimir:4", "root:3", "root:2", "root:1"]);
  const operator = { $ne: "x" } as unknown as string;
  assert.equal(await announcements.find("hugin", operator), null);
  assert.equal(await announcements.markSeen("hugin", operator), false);
}

test("announcements in memory keep the contract", () => contract(new MemoryAnnouncements()));

test("announcements in MongoDB keep the contract", { skip: url === undefined && "no TEST_MONGO_URL" }, async (context) => {
  const address = new URL(url!);
  address.pathname = `/announcements_test_${randomBytes(4).toString("hex")}`;
  const door = new Forwarder(address);
  await door.open();
  const direct = address.href;
  address.host = `127.0.0.1:${door.port}`;
  const mongo = new Mongo(address.href);
  const announcements = new MongoAnnouncements(mongo);
  context.after(async () => {
    await mongo.close();
    await door.shut();
    const client = await new MongoClient(direct).connect();
    await client.db().dropDatabase();
    await client.close();
  });
  await mongo.check();
  await contract(announcements);
  door.assertDurable();

  const lost = { ...notice, id: "root:lost", title: "Zagubione" };
  door.loseAnswerTo = lost.id;
  await assert.rejects(announcements.add(lost), { code: "UNKNOWN_OUTCOME" });
  door.loseAnswerTo = undefined;
  assert.equal((await announcements.add({ ...lost, at: 99 })).at, lost.at);
  assert.equal((await announcements.list("hugin", false, 10)).filter(({ title }) => title === lost.title).length, 1);
});

test("an announcement waits for everybody until it is ticked off or withdrawn", async (context) => {
  context.mock.method(console, "warn", () => undefined);
  const office = new OfficeFixture();
  const gate = new Gate("app-data", office.files, office.clock);
  const app = createService({ gate, schema, operations: operations(new MemoryLetters(), new MemoryAnnouncements(), gate, office.clock), health: () => ({}) });
  const server = app.listen(0, "127.0.0.1");
  context.after(() => (server.close(), office.remove()));
  await new Promise((resolve) => server.once("listening", resolve));

  const send = async (account: string, action: string, query: string, variables: object): Promise<any> => {
    const body = JSON.stringify({ query, variables });
    const response = await fetch(`http://127.0.0.1:${(server.address() as AddressInfo).port}/graphql`, {
      method: "POST", headers: { "x-agents-seal": office.request(account, "app-data", action, "data/announcement", body) }, body,
    });
    const { data, errors } = await response.json() as any;
    return errors === undefined ? Object.values(data)[0] : errors[0].extensions.code;
  };
  const announce = (account: string, changes: object = {}) => send(account, "append",
    "mutation($title: String!, $text: String!, $clientMessageId: ID!) { announce(title: $title, text: $text, clientMessageId: $clientMessageId) { id author at title text withdrawnAt seenByMe } }",
    { title: " Przerwa ", text: "Jutro", clientMessageId: "przerwa", ...changes });
  const list = (account: string, changes: object = {}) => send(account, "read",
    "query($onlyUnseen: Boolean!, $before: ID, $first: Int! = 50) { announcements(onlyUnseen: $onlyUnseen, before: $before, first: $first) { items { id title withdrawnAt } next } }",
    { onlyUnseen: true, ...changes });
  const read = (account: string, id: string) => send(account, "read", "query($id: ID!) { announcement(id: $id) { text seenByMe withdrawnAt } }", { id });
  const tickOff = (account: string, id: string) => send(account, "read", "mutation($id: ID!) { markAnnouncementSeen(id: $id) }", { id });
  const withdraw = (account: string, id: string) => send(account, "append", "mutation($id: ID!) { withdrawAnnouncement(id: $id) { id withdrawnAt } }", { id });

  const first = await announce("root");
  assert.deepEqual(first, { id: "root:przerwa", author: "root", at: office.now, title: "Przerwa", text: "Jutro", withdrawnAt: null, seenByMe: true });
  assert.deepEqual(await announce("root"), first);
  assert.equal(await announce("root", { text: "Pojutrze" }), "CONFLICT");
  assert.equal(await announce("mimir"), "NO_RIGHT");
  for (const wrong of [{ title: " " }, { title: "x".repeat(161) }, { text: " " }, { text: "x".repeat(10_001) }, { clientMessageId: "a:b" }]) {
    assert.equal(await announce("root", wrong), "BAD_VALUE");
  }

  assert.deepEqual(await list("mimir"), { items: [{ id: first.id, title: "Przerwa", withdrawnAt: null }], next: null });
  assert.deepEqual(await read("mimir", first.id), { text: "Jutro", seenByMe: false, withdrawnAt: null });
  assert.equal((await list("mimir")).items.length, 1, "reading ticks off nothing");
  assert.equal(await tickOff("mimir", first.id), true);
  assert.deepEqual((await list("mimir")).items, []);
  assert.equal((await list("mimir", { onlyUnseen: false })).items.length, 1);
  assert.equal((await list("hugin")).items.length, 1);

  // Somebody given the right announces too, and withdraws their own; the human withdraws any.
  office.writeGrant("mimir", { actions: ["append"], resource: "data/announcement", scope: "exact" });
  const second = await announce("mimir", { clientMessageId: "targ", title: "Targ" });
  assert.equal(await withdraw("mimir", first.id), "NO_RIGHT");
  assert.equal(await withdraw("hugin", second.id), "NO_RIGHT");
  const page = await list("hugin", { first: 1 });
  assert.deepEqual(await list("hugin", { first: 1, before: page.next }).then(({ items, next }) => [page.items[0].id, items[0].id, next].sort()), [null, first.id, second.id].sort());
  office.now += 5;
  assert.deepEqual(await withdraw("root", second.id), { id: second.id, withdrawnAt: office.now });
  assert.deepEqual((await list("hugin")).items.map(({ id }: any) => id), [first.id]);
  assert.equal((await read("hugin", second.id)).withdrawnAt, office.now);
  for (const ask of [read, tickOff]) assert.equal(await ask("hugin", "root:nie-ma"), "NOT_FOUND");
  assert.equal(await withdraw("root", "root:nie-ma"), "NOT_FOUND");
  assert.equal(await list("hugin", { first: 101 }), "BAD_VALUE");
  assert.equal(await list("hugin", { before: "root:nie-ma" }), "NOT_FOUND");
});
