/**
 * The connection over a real Redis (TEST_REDIS_URL), and without any. Other packages ask the same server at the
 * same time, so nothing here stops it, fills it up or leaves anything in it.
 */

import assert from "node:assert/strict";
import { test, type TestContext } from "node:test";
import { setTimeout as wait } from "node:timers/promises";
import { Forwarder } from "../../service/tests/forwarder.ts";
import { Redis } from "../src/index.ts";

const url = process.env.TEST_REDIS_URL;
const skip = { skip: url === undefined && "no TEST_REDIS_URL" };
const REFUSALS = { silent: { code: "SILENT", message: "cisza" }, full: "pełno" };

/** Behind a door that the test can shut or freeze. */
async function connect(context: TestContext): Promise<{ redis: Redis; door: Forwarder }> {
  context.mock.method(console, "error", () => undefined);
  const address = new URL(url!);
  const door = new Forwarder(address);
  await door.open();
  address.host = `127.0.0.1:${door.port}`;
  const redis = new Redis(address.href, REFUSALS);
  context.after(() => Promise.all([redis.close(), door.shut()]));
  await untilItAnswers(redis);
  return { redis, door };
}

/** It finds out by itself, without being asked. */
async function untilItAnswers(redis: Redis): Promise<void> {
  for (let time = 0; time < 100 && !redis.isAnswering; time += 1) await wait(50);
  assert.ok(redis.isAnswering, "Redis does not answer");
}

test("a Redis that was away is heard again, and the caller knows what may have happened", skip, async (context) => {
  const { redis, door } = await connect(context);
  door.loseAnswerTo = "zgubione";
  await assert.rejects(redis.change(() => redis.client.echo("zgubione")), { code: "UNKNOWN_OUTCOME" });
  assert.equal(redis.isAnswering, false);
  await untilItAnswers(redis);
  await assert.rejects(redis.ask(() => redis.client.echo("zgubione")), { code: "SILENT", message: "cisza" });
  door.loseAnswerTo = undefined;

  // Away altogether: nothing was sent, so nothing has happened.
  await door.shut();
  await wait(50);
  for (const send of [redis.ask.bind(redis), redis.change.bind(redis)]) await assert.rejects(send(() => redis.client.echo("x")), { code: "SILENT" });
  await door.open();
  await untilItAnswers(redis);
  assert.equal(await redis.ask(() => redis.client.echo("jestem")), "jestem");
});

test("a Redis that has frozen is not waited for", skip, async (context) => {
  const { redis, door } = await connect(context);
  door.freeze();
  const [reading, writing] = await Promise.allSettled([redis.ask(() => redis.client.echo("x")), redis.change(() => redis.client.echo("x"))]);
  assert.equal((reading as PromiseRejectedResult).reason.code, "SILENT");
  assert.equal((writing as PromiseRejectedResult).reason.code, "UNKNOWN_OUTCOME");
  assert.equal(redis.isAnswering, false);
  // Connected all the time, so nothing tells when it has thawed: the next question does.
  door.thaw();
  await redis.check();
  assert.equal(redis.isAnswering, true);
});

test("a full Redis is named, and its other refusals stay what they are", skip, async (context) => {
  const { redis } = await connect(context);
  const refuse = (words: string) => redis.change(() => redis.client.eval(`return redis.error_reply('${words}')`));
  await assert.rejects(refuse("OOM command not allowed when used memory > maxmemory"), { code: "CAPACITY_EXCEEDED", message: "pełno" });
  await assert.rejects(refuse("ERR something else"), { message: /something else/ });
  assert.equal(redis.isAnswering, true);
});

test("a server that is not there is reported, not waited for", async (context) => {
  context.mock.method(console, "error", () => undefined);
  const redis = new Redis("redis://127.0.0.1:1", REFUSALS);
  await assert.rejects(redis.change(() => redis.client.ping()), { code: "SILENT" });
  await assert.rejects(redis.check(), { code: "SILENT" });
  assert.equal(redis.isAnswering, false);
  await redis.close();
});
