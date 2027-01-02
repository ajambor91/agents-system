/** The book of domains over a real MongoDB (TEST_MONGO_URL), and in memory. */

import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { test } from "node:test";
import { MongoClient } from "mongodb";
import type { DescribedDomain, Description } from "shared-memory";
import { disposableMongo, needsMongo } from "../../shared/lib/mongo/tests/disposable.ts";
import { MongoDomains, type Domains } from "../src/domains.ts";
import { MemoryDomains } from "./memory-domains.ts";

const seal = { kid: "k", payload: "p", signature: "s" };
const version = (id: number, name: string, changes: Partial<Description> = {}, messageId = `m-${id}`): DescribedDomain =>
  ({ id, messageId, at: 100 + id, content: { name, purpose: "Próby", fields: [{ name: "stan", isRequired: true, values: ["szkic"] }], isOpen: true, ...changes }, seal });

async function contract(domains: Domains, mimir: string, hugin: string): Promise<void> {
  assert.deepEqual([await domains.last(mimir), await domains.versions(mimir, "machiny", 9), await domains.current(mimir)], [0, [], []]);
  const written = [version(1, "piece"), version(2, "machiny"), version(3, "machiny", { purpose: "Koła" }), version(4, "piece", { isOpen: false }), version(5, "machiny", { fields: [] })];
  for (const one of written) assert.deepEqual(await domains.add(mimir, one), one);
  assert.equal(await domains.last(mimir), 5);
  assert.deepEqual(await domains.versions(mimir, "machiny", 9), [written[4], written[2], written[1]]);
  assert.deepEqual(await domains.versions(mimir, "machiny", 1), [written[4]]);
  // The signature covers the fields in their order, so the order has to come back too.
  assert.equal(JSON.stringify((await domains.versions(mimir, "piece", 9))[1]!.content), JSON.stringify(written[0]!.content));
  assert.deepEqual(await domains.current(mimir), [{ newest: written[4], versions: 3 }, { newest: written[3], versions: 2 }]);

  assert.deepEqual(await domains.add(mimir, version(6, "inna", {}, "m-1")), written[0]);
  assert.equal(await domains.add(mimir, version(5, "inna", {}, "inny")), null);
  assert.deepEqual([await domains.last(hugin), await domains.current(hugin)], [0, []]);
  assert.deepEqual(await domains.versions(mimir, { $ne: "" } as unknown as string, 9), []);
}

test("domains in memory keep the contract", () => contract(new MemoryDomains(), "mimir", "hugin"));

test("domains in MongoDB keep the contract", needsMongo, async (context) => {
  const { mongo, door } = await disposableMongo(context);
  const [mimir, hugin] = ["a", "b"].map((letter) => `test_${letter}${randomBytes(4).toString("hex")}`) as [string, string];
  const direct = await new MongoClient(process.env.TEST_MONGO_URL!).connect();
  context.after(async () => {
    for (const account of [mimir, hugin]) await direct.db(`agent_${account}`).dropDatabase();
    await direct.close();
  });
  await contract(new MongoDomains(mongo), mimir, hugin);
  door.assertDurable();
});
