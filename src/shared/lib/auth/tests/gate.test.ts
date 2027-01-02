/** What a service lets through, over real files of the office. */

import assert from "node:assert/strict";
import { chmodSync, renameSync, rmSync, symlinkSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, test } from "node:test";
import { ConfigurationInvalid, Gate, Refused } from "../src/index.ts";
import { NOW, OfficeFixture, TestKey } from "./office-fixture.ts";

const BODY = '{"query":"{ x }"}';
const THREAD = "data/room/sejm/thread/42";
let office: OfficeFixture;

beforeEach(() => void (office = new OfficeFixture()));
afterEach(() => office.remove());

const gate = () => new Gate("forum_ministerium", office.files, office.clock);
const refusal = (code: string) => (error: unknown) => {
  assert.ok(error instanceof Refused, String(error));
  assert.equal(error.code, code);
  return true;
};

/** Open the seal and do exactly what it names. */
async function pass(target: Gate, account = "mimir", action = "read", resource = THREAD, changes: object = {}, key?: TestKey): Promise<string | null> {
  return target.open(office.request(account, "forum_ministerium", action, resource, BODY, changes, key), Buffer.from(BODY)).authorize(action, resource);
}

test("without a right nothing passes, with one exactly what it names", async () => {
  const target = gate();
  await assert.rejects(pass(target), refusal("NO_RIGHT"));
  office.writeGrant("mimir");
  assert.equal(await pass(target), "g-1");
  await assert.rejects(pass(target, "mimir", "append"), refusal("NO_RIGHT"));
  await assert.rejects(pass(target, "mimir", "read", "data/room/sejmik"), refusal("NO_RIGHT"));
  await assert.rejects(pass(target, "hugin"), refusal("NO_RIGHT"));
  office.now += 3600;
  await assert.rejects(pass(target), refusal("NO_RIGHT"));
});

test("a revoked right and a new ban work at once, without a restart", async () => {
  const target = gate();
  office.writeGrant("mimir");
  await pass(target);
  office.writeBans([{ banId: "b-1", subject: "*", actions: ["read"], resource: "data/room", reason: "remont" }]);
  await assert.rejects(pass(target), refusal("BANNED"));
  office.writeGrant("mimir", { overrides: ["b-1"] });
  await pass(target);
  office.writeBans([{ banId: "b-2", subject: "mimir", actions: ["read"], resource: "data/room", reason: "nowszy" }]);
  await assert.rejects(pass(target), refusal("BANNED"));
  office.writeBans([]);
  rmSync(join(office.registryDirectory, "grants/mimir/g-1.json"));
  await assert.rejects(pass(target), refusal("NO_RIGHT"));
});

test("the hard barrier stands above every grant", async () => {
  office.writeRules({ enabled: true, rules: [{ resource: "data/room/sejm", actions: ["*"], who: "everyone", reason: "zamknięte" }] });
  office.writeGrant("mimir");
  const target = gate();
  assert.equal(target.hasHardBarrier, true);
  await assert.rejects(pass(target), refusal("HARD_BARRIER"));
});

test("a grant belongs to the key it was given for and to the office that sealed it", async () => {
  const target = gate();
  office.writeGrant("mimir", { subjectKid: new TestKey().kid });
  await assert.rejects(pass(target), refusal("NO_RIGHT"));
  office.writeGrant("mimir", {}, office.agents.get("mimir")!);
  await assert.rejects(pass(target), refusal("NO_RIGHT"));
  office.writeGrant("mimir", {}, new TestKey());
  await assert.rejects(pass(target), refusal("NO_RIGHT"));
  assert.deepEqual(office.files.grants("mimir", office.files.keys(), NOW).ignored, { "g-1": "UNKNOWN_KEY" });
  // A grant for Mimir laid in Hugin's directory gives Hugin nothing.
  office.writeGrant("hugin", { subject: "mimir" });
  await assert.rejects(pass(target, "hugin"), refusal("NO_RIGHT"));
});

test("a grant with a limit of uses is refused, because nobody counts them here", async () => {
  office.writeGrant("mimir", { maxUses: 1 });
  await assert.rejects(pass(gate()), refusal("RESERVATION_REQUIRED"));
});

test("one seal, one body, one service, one deed", async () => {
  office.writeGrant("mimir", { actions: ["read", "append"] });
  const target = gate();
  const seal = office.request("mimir", "forum_ministerium", "read", THREAD, BODY);
  assert.throws(() => target.open(seal, Buffer.from(`${BODY} `)), refusal("BODY_MISMATCH"));
  assert.throws(() => target.open(office.request("mimir", "mail_ministerium", "read", THREAD, BODY), Buffer.from(BODY)), refusal("WRONG_AUDIENCE"));
  const caller = target.open(seal, Buffer.from(BODY));
  await assert.rejects(caller.authorize("append", THREAD), refusal("BODY_MISMATCH"));
  await assert.rejects(caller.authorize("read", "data/room/sejm/thread/43"), refusal("BODY_MISMATCH"));
  await caller.authorize("read", THREAD);
  await assert.rejects(caller.authorize("read", THREAD), refusal("REPLAYED"));
  await assert.rejects(target.open(seal, Buffer.from(BODY)).authorize("read", THREAD), refusal("REPLAYED"));
});

test("the same request sent twice at the same moment passes once", async () => {
  office.writeGrant("mimir");
  const target = gate();
  const seal = office.request("mimir", "forum_ministerium", "read", THREAD, BODY);
  const results = await Promise.allSettled(Array.from({ length: 20 }, async () => target.open(seal, Buffer.from(BODY)).authorize("read", THREAD)));
  assert.equal(results.filter((result) => result.status === "fulfilled").length, 1);
});

test("a request opened in its last second and used in the next one does not pass, not even for the first time", async () => {
  office.writeGrant("mimir");
  const target = gate();
  const [used, fresh] = [0, 1].map(() => office.request("mimir", "forum_ministerium", "read", THREAD, BODY));
  await target.open(used, Buffer.from(BODY)).authorize("read", THREAD);
  office.now += 59;
  const callers = [used, fresh].map((seal) => target.open(seal, Buffer.from(BODY)));
  office.now += 1;
  for (const caller of callers) await assert.rejects(caller.authorize("read", THREAD), refusal("EXPIRED"));
});

test("a request from before the start of the service does not pass", async () => {
  office.writeGrant("mimir");
  const seal = office.request("mimir", "forum_ministerium", "read", THREAD, BODY);
  office.now += 5;
  await assert.rejects(async () => gate().open(seal, Buffer.from(BODY)).authorize("read", THREAD), refusal("REPLAYED"));
});

test("no seal, a strange seal and a stranger's key", async () => {
  const target = gate();
  const body = Buffer.from(BODY);
  for (const seal of [undefined, "", "null", "[]", "{}", "x", '{"kid":"x"}']) assert.throws(() => target.open(seal, body), refusal("MALFORMED_SEAL"));
  await assert.rejects(pass(target, "mimir", "read", THREAD, {}, new TestKey()), refusal("UNKNOWN_KEY"));
  await assert.rejects(pass(target, "mimir", "read", THREAD, {}, office.agents.get("hugin")), refusal("WRONG_SUBJECT"));
  await assert.rejects(pass(target, "mimir", "read", THREAD, {}, office.officeKey), refusal("WRONG_ROLE"));
});

test("a withdrawn key stops at once", async () => {
  office.writeGrant("mimir");
  const target = gate();
  const old = office.agents.get("mimir")!;
  office.agents.delete("mimir");
  for (const [state, code] of [["retiring", "KEY_RETIRING"], ["revoked", "KEY_REVOKED"]] as const) {
    office.extraKeys = [old.entry("agent", "mimir", state)];
    office.writeKeys();
    await assert.rejects(pass(target, "mimir", "read", THREAD, {}, old), refusal(code));
  }
});

test("a gate does not start without files it can trust", () => {
  const rules = () => join(office.publicDirectory, "rules.json");
  const broken: Record<string, () => void> = {
    "not JSON": () => office.write("public/rules.json", "{"),
    "another version": () => office.write("public/rules.json", { schema_version: 2, kind: "data-rules", hard_barrier: null, basic_rights: [] }),
    "rules of the other office": () => office.write("public/rules.json", { schema_version: 1, kind: "ipc-rules", hard_barrier: null, basic_rights: [] }),
    "an unknown field": () => office.write("public/rules.json", { schema_version: 1, kind: "data-rules", hard_barrier: null, basic_rights: [], bariera: {} }),
    "a barrier without rules": () => office.writeRules({ enabled: true, rules: [] }),
    "writable by the group": () => chmodSync(rules(), 0o664),
    "a directory writable by all": () => chmodSync(office.publicDirectory, 0o777),
    "a link": () => (renameSync(rules(), join(office.directory, "real.json")), symlinkSync(join(office.directory, "real.json"), rules())),
    "missing rules": () => rmSync(rules()),
    "missing keys": () => rmSync(join(office.publicDirectory, "keys.json")),
    "missing bans": () => rmSync(join(office.registryDirectory, "bans.json")),
  };
  for (const [name, breakIt] of Object.entries(broken)) {
    office.remove();
    office = new OfficeFixture();
    breakIt();
    assert.throws(gate, name === "a link" ? /ELOOP/ : ConfigurationInvalid, name);
  }
});

test("bans that cannot be read close the service, they do not open it", async () => {
  office.writeGrant("mimir");
  const target = gate();
  office.write("registry/bans.json", "[]");
  await assert.rejects(pass(target), ConfigurationInvalid);
  rmSync(join(office.registryDirectory, "bans.json"));
  await assert.rejects(pass(target), ConfigurationInvalid);
});

test("a caller may ask about other deeds, and asking uses nothing up", async () => {
  office.writeGrant("mimir", { actions: ["read", "manage"] });
  office.writeBans([{ banId: "b-1", subject: "mimir", actions: ["*"], resource: "data/room/sejm/thread/43", reason: "zamknięte" }]);
  const caller = gate().open(office.request("mimir", "forum_ministerium", "read", THREAD, BODY), Buffer.from(BODY));
  const asked = () => [["read", THREAD], ["manage", THREAD], ["append", THREAD], ["read", "data/room/sejm/thread/43"], ["read", "data/room"], ["read", "../x"]]
    .map(([action, resource]) => caller.may(action!, resource!));
  assert.deepEqual(asked(), [true, true, false, false, false, false]);
  assert.equal(await caller.authorize("read", THREAD), "g-1");
  // One request is judged by one state; the next one sees the change.
  office.writeBans([]);
  assert.equal(caller.may("read", "data/room/sejm/thread/43"), false);
  assert.equal(gate().open(office.request("mimir", "forum_ministerium", "read", THREAD, BODY), Buffer.from(BODY)).may("read", "data/room/sejm/thread/43"), true);
});

test("a right with a limit or to one exact text is not a right to look around", () => {
  for (const change of [{ maxUses: 1 }, { bodySha256: "a".repeat(64) }]) {
    office.writeGrant("mimir", change);
    assert.equal(gate().open(office.request("mimir", "forum_ministerium", "read", THREAD, BODY), Buffer.from(BODY)).may("read", THREAD), false);
  }
});

test("only a well described room gets into the catalogue", () => {
  office.writeRooms([{ place: "market/rynek" }, { place: "room/rada", retentionHours: 72, state: "closed", openedBy: "mimir" }]);
  assert.deepEqual(office.files.rooms().map(({ place, state }) => [place, state]), [["market/rynek", "open"], ["room/rada", "closed"]]);
  for (const wrong of [{ place: "rynek" }, { place: "market/" }, { place: "market/Rynek" }, { place: "market/rynek/x" }, { place: "mail/box" }, { place: "market/rynek\n" },
    { retentionHours: 0 }, { retentionHours: 73 }, { retentionHours: 1.5 }, { retentionHours: "24" }, { state: "ajar" }, { purpose: " " }, { purpose: "x".repeat(201) },
    { openedBy: "Root" }, { extra: 1 }]) {
    office.writeRooms([{ place: "market/rynek", ...wrong }]);
    assert.throws(() => office.files.rooms(), ConfigurationInvalid, JSON.stringify(wrong));
  }
  rmSync(join(office.registryDirectory, "rooms.json"));
  assert.throws(() => office.files.rooms(), ConfigurationInvalid);
});
