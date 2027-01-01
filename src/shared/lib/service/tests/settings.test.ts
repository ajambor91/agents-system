import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { DatabaseLine, setting } from "../src/index.ts";

test("a setting comes from a file, the environment or the fallback, in this order", (context) => {
  const directory = mkdtempSync(join(tmpdir(), "setting-"));
  context.after(() => (rmSync(directory, { recursive: true }), delete process.env.TEST_URL, delete process.env.TEST_URL_FILE));
  assert.equal(setting("TEST_URL", "fallback"), "fallback");
  process.env.TEST_URL = "environment";
  assert.equal(setting("TEST_URL", "fallback"), "environment");
  writeFileSync(join(directory, "url"), "file\n");
  process.env.TEST_URL_FILE = join(directory, "url");
  assert.equal(setting("TEST_URL", "fallback"), "file");
  // A missing file is a fault to see, not a reason to use something else.
  process.env.TEST_URL_FILE = join(directory, "missing");
  assert.throws(() => setting("TEST_URL", "fallback"), { code: "ENOENT" });
});

test("only a silent database becomes DATABASE_UNAVAILABLE", async () => {
  let connect = async () => undefined;
  const line = new DatabaseLine(() => connect(), "cisza");
  const fail = (name: string) => () => Promise.reject(Object.assign(new Error("szczegóły"), { name }));
  assert.equal(line.isAnswering, false);
  assert.equal(await line.ask(async () => 1), 1);
  assert.equal(line.isAnswering, true);
  await assert.rejects(line.ask(fail("MongoServerError")), { message: "szczegóły" });
  assert.equal(line.isAnswering, true);
  await assert.rejects(line.ask(fail("MongoNetworkError")), { code: "DATABASE_UNAVAILABLE", message: "cisza" });
  assert.equal(line.isAnswering, false);
  // Every question knocks again, so a database that comes back is heard.
  connect = fail("MongoServerSelectionError") as typeof connect;
  await assert.rejects(line.ask(async () => 1), { code: "DATABASE_UNAVAILABLE" });
  await assert.rejects(line.change(async () => 1), { code: "DATABASE_UNAVAILABLE" });
  connect = async () => undefined;
  assert.equal(await line.ask(async () => 2), 2);
});

test("a change is called undone only when it was never sent", async () => {
  const line = new DatabaseLine(async () => undefined, "cisza");
  const fail = (name: string) => () => Promise.reject(Object.assign(new Error("szczegóły"), { name }));
  for (const name of ["MongoServerSelectionError", "MongoPoolClearedError"]) await assert.rejects(line.change(fail(name)), { code: "DATABASE_UNAVAILABLE" });
  for (const name of ["MongoNetworkError", "MongoNetworkTimeoutError", "PoolClearedOnNetworkError"]) {
    await assert.rejects(line.change(fail(name)), { code: "UNKNOWN_OUTCOME" });
    await assert.rejects(line.ask(fail(name)), { code: "DATABASE_UNAVAILABLE" });
  }
  assert.equal(line.isAnswering, false);
});
