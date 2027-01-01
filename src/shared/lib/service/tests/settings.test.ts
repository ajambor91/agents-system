import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { setting } from "../src/index.ts";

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
