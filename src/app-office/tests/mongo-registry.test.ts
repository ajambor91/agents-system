/** The registry over a real MongoDB (TEST_MONGO_URL), and in memory. */

import assert from "node:assert/strict";
import { test } from "node:test";
import { parseBan, type Room } from "shared-auth";
import type { SignedApplication } from "../src/applications.ts";
import { MongoRegistry, type Registry, type StoredGrant } from "../src/registry.ts";
import { disposableMongo, needsMongo } from "../../shared/lib/mongo/tests/disposable.ts";
import { MemoryRegistry } from "./memory-registry.ts";

const sealed = { kid: "k", payload: "p", signature: "s" };
const grant: StoredGrant = { grantId: "g-1", account: "mimir", sealed, expiresAt: 100, revokedAt: null };
const application = { id: "w-1", account: "mimir", createdAt: 1, state: "OPEN" } as unknown as SignedApplication;
const ban = parseBan({ banId: "b-1", subject: "*", actions: ["read"], resource: "data/room", reason: "remont" });

async function contract(registry: Registry): Promise<void> {
  assert.equal(await registry.isFounded(), false);
  await registry.found(1);
  await registry.found(2);
  assert.equal(await registry.isFounded(), true);

  await registry.saveApplication(application);
  await registry.saveApplication({ ...application, state: "APPROVED" });
  await registry.saveApplication({ ...application, id: "w-2", account: "hugin", createdAt: 2 });
  assert.deepEqual(await registry.application("w-1"), { ...application, state: "APPROVED" });
  assert.equal(await registry.application("w-3"), null);
  assert.deepEqual((await registry.applications(null)).map((item) => item.id), ["w-1", "w-2"]);
  assert.deepEqual((await registry.applications("hugin")).map((item) => item.id), ["w-2"]);
  // An operator of the query language in place of a text finds nothing.
  assert.deepEqual(await registry.applications({ $ne: "x" } as unknown as string), []);
  assert.equal(await registry.application({ $ne: "x" } as unknown as string), null);

  await registry.addGrant(grant);
  await registry.addGrant({ ...grant, account: "hugin" });
  assert.deepEqual(await registry.standingGrants(99), [grant]);
  assert.deepEqual(await registry.standingGrants(100), []);
  await registry.resealGrant("g-1", { ...sealed, kid: "k2" });
  assert.equal((await registry.standingGrants(99))[0]!.sealed.kid, "k2");
  assert.equal(await registry.revokeGrant({ $ne: "x" } as unknown as string, 50), null);
  assert.equal(await registry.revokeGrant("g-1", 50), "mimir");
  assert.equal(await registry.revokeGrant("g-1", 51), null);
  await registry.addGrant(grant);
  assert.deepEqual(await registry.standingGrants(99), []);

  await registry.addBan(ban);
  assert.deepEqual(await registry.bans(), [ban]);
  assert.equal(await registry.removeBan("b-1"), true);
  assert.equal(await registry.removeBan("b-1"), false);

  const room: Room = { place: "market/rynek", purpose: "Spotkania", retentionHours: 24, state: "open", openedBy: "root" };
  await registry.saveRoom(room);
  await registry.saveRoom({ ...room, place: "market/debata" });
  await registry.saveRoom({ ...room, state: "closed" });
  assert.deepEqual(await registry.rooms(), [{ ...room, place: "market/debata" }, { ...room, state: "closed" }]);
  await registry.appendJournal({ event: "x" });
}

test("the registry in memory keeps the contract", () => contract(new MemoryRegistry()));

test("the registry in MongoDB keeps the contract", needsMongo, async (context) => {
  const { mongo, door } = await disposableMongo(context);
  const registry = new MongoRegistry(mongo);
  await contract(registry);
  door.assertDurable();

  // The line breaks when the database has already written: nobody may hear that nothing happened.
  door.loseAnswerTo = "g-lost";
  await assert.rejects(registry.addGrant({ ...grant, grantId: "g-lost" }), { code: "UNKNOWN_OUTCOME" });
  door.loseAnswerTo = "b-lost";
  await assert.rejects(registry.addBan({ ...ban, banId: "b-lost" }), { code: "UNKNOWN_OUTCOME" });
  door.loseAnswerTo = undefined;
  assert.ok((await registry.standingGrants(1)).some((item) => item.grantId === "g-lost"));
  assert.ok((await registry.bans()).some((item) => item.banId === "b-lost"));
});
