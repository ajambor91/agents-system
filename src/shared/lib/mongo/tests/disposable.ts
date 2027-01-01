import { randomBytes } from "node:crypto";
import type { TestContext } from "node:test";
import { MongoClient } from "mongodb";
import { Forwarder } from "../../service/tests/forwarder.ts";
import { Mongo } from "../src/index.ts";

const url = process.env.TEST_MONGO_URL;
export const needsMongo = { skip: url === undefined && "no TEST_MONGO_URL" };

/** A database of this test alone, behind a door that the test can shut. Both are gone after the test, also when it fails. */
export async function disposableMongo(context: TestContext): Promise<{ mongo: Mongo; door: Forwarder }> {
  const address = new URL(url!);
  address.pathname = `/test_${randomBytes(4).toString("hex")}`;
  const direct = address.href;
  const door = new Forwarder(address);
  await door.open();
  address.host = `127.0.0.1:${door.port}`;
  const mongo = new Mongo(address.href, "cisza");
  context.after(async () => {
    await mongo.close(); // an open connection would keep the process alive
    await door.shut();
    const client = await new MongoClient(direct).connect();
    await client.db().dropDatabase();
    await client.close();
  });
  return { mongo, door };
}
