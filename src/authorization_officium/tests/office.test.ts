/** Applications, rights and bans, judged afterwards by the same gate every service has. */

import assert from "node:assert/strict";
import { chmodSync, readdirSync, readFileSync, statSync } from "node:fs";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { afterEach, beforeEach, test } from "node:test";
import { ConfigurationInvalid, Gate, Refused } from "shared-auth";
import { createService } from "shared-service";
import { BASIC_RIGHTS, OfficeFixture, TestKey } from "../../shared/lib/auth/tests/office-fixture.ts";
import { operations, schema } from "../src/api.ts";
import { DiskCopies } from "../src/copies.ts";
import { Office } from "../src/office.ts";
import { SigningKey } from "../src/signing-key.ts";
import { MemoryRegistry } from "./memory-registry.ts";

const DAY = 24 * 3600;
const APPLICATIONS = "data/office/applications";
const RIGHTS = "data/office/rights";
const APPLY = "mutation($actions: [String!]!, $resource: String!, $scope: String!, $days: Int!, $reason: String!) { r: apply(actions: $actions, resource: $resource, scope: $scope, days: $days, reason: $reason) { id state bans { banId } } }";
const WISH = { actions: ["read", "append"], resource: "data/room/sejm", scope: "subtree", days: 7, reason: "Chcę radzić z innymi" };
const GRANT = "mutation($account: String!, $actions: [String!]!, $resource: String!, $scope: String!, $days: Int!, $lifts: [String!]!) { r: grant(account: $account, actions: $actions, resource: $resource, scope: $scope, days: $days, lifts: $lifts) { grant { grantId exp } stillBanned { banId } } }";
let office: OfficeFixture;
let server: Server;
let forum: Gate;
let registry: MemoryRegistry;
let core: Office;

const readKey = () => SigningKey.read(join(office.privateDirectory, "office.key"));

function openOffice(key?: SigningKey): Office {
  return new Office({ files: office.files, registry, copies: new DiskCopies(office.registryDirectory), readKey: key === undefined ? readKey : () => key, clock: office.clock });
}

beforeEach(async () => {
  office = new OfficeFixture();
  office.write("private/office.key", `${office.officeKey.seed}\n`, 0o400);
  console.warn = console.error = () => undefined;
  registry = new MemoryRegistry();
  core = openOffice();
  const app = createService({ gate: new Gate("authorization_officium", office.files, office.clock), schema, operations: operations(core), health: () => ({}) });
  await new Promise<void>((resolve) => void (server = app.listen(0, "127.0.0.1", resolve)));
  forum = new Gate("forum_ministerium", office.files, office.clock);
});
afterEach(() => (server.close(), office.remove()));

async function send(account: string, action: string, resource: string, query: string, variables: object = {}): Promise<any> {
  const body = JSON.stringify({ query, variables });
  const response = await fetch(`http://127.0.0.1:${(server.address() as AddressInfo).port}/graphql`, {
    method: "POST", headers: { "x-agents-seal": office.request(account, "authorization_officium", action, resource, body) }, body,
  });
  const content = await response.json() as any;
  return content.errors === undefined ? content.data.r : content.errors[0].extensions.code;
}

const apply = (account = "mimir", changes: object = {}) => send(account, "append", `${APPLICATIONS}/${account}`, APPLY, { ...WISH, ...changes });
const collect = (account: string, id: string) =>
  send(account, "change", `${APPLICATIONS}/${account}`, "mutation($id: ID!) { r: collect(id: $id) { state grantId } }", { id });
const approve = (id: string, lifts: string[] = [], by = "root") =>
  send(by, "manage", APPLICATIONS, "mutation($id: ID!, $lifts: [String!]!) { r: approve(id: $id, lifts: $lifts) { state } }", { id, lifts });
const reject = (id: string) => send("root", "manage", APPLICATIONS, 'mutation($id: ID!) { r: reject(id: $id, note: "nie teraz") { state note } }', { id });
const grant = (account: string, changes: object = {}, by = "root") => send(by, "manage", RIGHTS, GRANT, { ...WISH, reason: undefined, account, lifts: [], ...changes });
const ban = (account: string, resource: string) => send("root", "manage", RIGHTS,
  'mutation($account: String!, $resource: String!) { r: ban(account: $account, actions: ["*"], resource: $resource, reason: "remont") { banId } }', { account, resource });

const openRoom = (place: string, changes: object = {}, by = "root") => send(by, "append", `data/catalog/${place}`,
  "mutation($place: ID!, $purpose: String!, $retentionHours: Int!) { r: openRoom(place: $place, purpose: $purpose, retentionHours: $retentionHours) { place purpose retentionHours state openedBy } }",
  { place, purpose: "Swobodne spotkania", retentionHours: 24, ...changes });
const closeRoom = (place: string, by = "root") => send(by, "change", `data/catalog/${place}`, "mutation($place: ID!) { r: closeRoom(place: $place) { state } }", { place });
const places = () => office.files.rooms().map(({ place, state }) => `${place} ${state}`);

async function mayRead(account: string, resource = "data/room/sejm/thread/1"): Promise<string> {
  try {
    await forum.open(office.request(account, "forum_ministerium", "read", resource, "x"), Buffer.from("x")).authorize("read", resource);
    return "OK";
  } catch (error) {
    return (error as Refused).code;
  }
}

test("from an application to a right that every service honours", async () => {
  const { id, state } = await apply();
  assert.equal(state, "OPEN");
  assert.match(id, /^w-[0-9a-f]{32}$/);
  assert.equal(await collect("mimir", id), "NOT_APPROVED");
  assert.equal(await mayRead("mimir"), "NO_RIGHT");
  assert.deepEqual(await approve(id), { state: "APPROVED" });
  assert.equal(await mayRead("mimir"), "NO_RIGHT");
  office.now += 3 * DAY;
  const collected = await collect("mimir", id);
  assert.deepEqual(collected, { state: "COLLECTED", grantId: `g-${id.slice(2)}` });
  assert.equal(await mayRead("mimir"), "OK");
  // The seven days run from the day the right was taken, and coming again does not prolong them.
  office.now += 6 * DAY;
  assert.deepEqual(await collect("mimir", id), collected);
  assert.equal(await mayRead("mimir"), "OK");
  office.now += DAY;
  assert.equal(await mayRead("mimir"), "NO_RIGHT");
});

test("somebody else's number gives nothing", async () => {
  const { id } = await apply();
  await approve(id);
  assert.equal(await collect("hugin", id), "NOT_FOUND");
  assert.equal(await send("hugin", "change", `${APPLICATIONS}/mimir`, "mutation($id: ID!) { r: collect(id: $id) { state } }", { id }), "BODY_MISMATCH");
  assert.equal(await send("hugin", "read", `${APPLICATIONS}/mimir`, '{ r: applications(account: "mimir") { id } }'), "NO_RIGHT");
  assert.equal(await send("hugin", "read", APPLICATIONS, "{ r: applications { id } }"), "NO_RIGHT");
  assert.deepEqual(await send("mimir", "read", `${APPLICATIONS}/mimir`, '{ r: applications(account: "mimir") { id state } }'), [{ id, state: "APPROVED" }]);
});

test("a rejected or forgotten application gives nothing", async () => {
  const first = await apply();
  assert.deepEqual(await reject(first.id), { state: "REJECTED", note: "nie teraz" });
  assert.equal(await collect("mimir", first.id), "NOT_APPROVED");
  assert.equal(await approve(first.id), "ALREADY_DECIDED");
  const second = await apply();
  office.now += 14 * DAY;
  assert.equal(await approve(second.id), "ALREADY_DECIDED");
  const third = await apply();
  await approve(third.id);
  office.now += 30 * DAY;
  assert.equal(await collect("mimir", third.id), "NOT_APPROVED");
});

test("no agent decides, not even one that was given the whole data branch", async () => {
  const { id } = await apply();
  assert.equal(await approve(id, [], "mimir"), "NO_RIGHT");
  assert.equal(await grant("mimir", {}, "mimir"), "NO_RIGHT");
  // Such a grant cannot be given here; even one made some other way does not help.
  office.writeGrant("mimir", { actions: ["manage"], resource: "data" });
  assert.equal(await approve(id, [], "mimir"), "NO_RIGHT");
  assert.equal(await grant("mimir", {}, "mimir"), "NO_RIGHT");
});

test("rights over the office are neither given nor applied for", async () => {
  for (const wish of [{ resource: "data/office" }, { resource: RIGHTS, scope: "exact" }, { resource: "data" }, { resource: "ipc/main" }, { resource: "data/../x" },
    { actions: [] }, { actions: ["*"] }, { actions: ["call"] }, { actions: ["read", "read"] }, { scope: "all" }, { days: 0 }, { days: 366 }]) {
    assert.deepEqual([await apply("mimir", wish), wish], ["BAD_VALUE", wish]);
    assert.deepEqual([await grant("mimir", wish), wish], ["BAD_VALUE", wish]);
  }
  assert.equal(await apply("mimir", { reason: "  " }), "BAD_VALUE");
  assert.equal(await grant("nikt"), "NO_SUCH_AGENT");
});

test("the human sees the ban, and only a ban seen is lifted", async () => {
  const { banId } = await ban("*", "data/room/sejm");
  assert.match(banId, /^b-[0-9a-f]{32}$/, "a right lifts a ban by its number, so it must never come twice");
  const { id, bans } = await apply();
  assert.deepEqual(bans, [{ banId }]);
  assert.equal(await approve(id, ["b-unknown"]), "BAD_VALUE");
  await approve(id, [banId]);
  await collect("mimir", id);
  assert.equal(await mayRead("mimir"), "OK");
  await ban("mimir", "data/room/sejm/thread");
  assert.equal(await mayRead("mimir"), "BANNED");
  assert.equal(await mayRead("mimir", "data/room/sejm"), "OK");
  assert.deepEqual((await grant("hugin")).stillBanned, [{ banId }]);
  assert.equal(await mayRead("hugin"), "BANNED");
  assert.equal(await send("root", "manage", RIGHTS, "mutation($banId: ID!) { r: unban(banId: $banId) }", { banId }), true);
  assert.equal(await mayRead("hugin"), "OK");
  assert.equal(await send("root", "manage", RIGHTS, "mutation($banId: ID!) { r: unban(banId: $banId) }", { banId }), "NOT_FOUND");
});

test("revoking works at once", async () => {
  const { grant: { grantId } } = await grant("mimir");
  assert.equal(await mayRead("mimir"), "OK");
  assert.equal(await send("root", "manage", RIGHTS, "mutation($id: ID!) { r: revoke(grantId: $id) }", { id: grantId }), "mimir");
  assert.equal(await mayRead("mimir"), "NO_RIGHT");
  assert.equal(await send("root", "manage", RIGHTS, 'mutation { r: revoke(grantId: "../../bans") }'), "NOT_FOUND");
});

test("an account sees its own rights, the human everybody's", async () => {
  await grant("mimir");
  await grant("hugin");
  const query = "query($account: String) { r: rights(account: $account) { grants { subject } dead { code } } }";
  assert.deepEqual((await send("mimir", "read", `${RIGHTS}/mimir`, query, { account: "mimir" })).grants, [{ subject: "mimir" }]);
  assert.equal(await send("mimir", "read", `${RIGHTS}/hugin`, query, { account: "hugin" }), "NO_RIGHT");
  assert.equal(await send("mimir", "read", RIGHTS, query), "NO_RIGHT");
  assert.equal((await send("root", "read", RIGHTS, query)).grants.length, 2);
});

test("an agent cannot drown the human in applications", async () => {
  for (let count = 0; count < 5; count += 1) assert.equal((await apply()).state, "OPEN");
  assert.equal(await apply(), "TOO_MANY_APPLICATIONS");
  assert.equal((await apply("hugin")).state, "OPEN");
});

test("after an ordinary change of key the rights follow, after a theft they do not", async () => {
  await grant("mimir");
  for (const [state, may] of [["retiring", "OK"], ["revoked", "NO_RIGHT"]] as const) {
    const old = office.agents.get("mimir")!;
    office.agents.set("mimir", new TestKey());
    office.extraKeys.push(old.entry("agent", "mimir", state));
    office.writeKeys();
    assert.equal(await mayRead("mimir"), "NO_RIGHT");
    await core.synchronize();
    assert.equal(await mayRead("mimir"), may);
  }
});

test("rights outlive an ordinary change of the office's key, but not its theft", async () => {
  const { id } = await apply();
  await grant("mimir");
  const old = office.officeKey;
  const change = async (state: string) => {
    office.officeKey = new TestKey();
    office.extraKeys = [old.entry("office", "data", state)];
    office.writeKeys();
    // The new public key is known a moment before the private one: nothing may be sealed with the old one then.
    await assert.rejects(core.synchronize(), ConfigurationInvalid);
    chmodSync(join(office.privateDirectory, "office.key"), 0o600);
    office.write("private/office.key", office.officeKey.seed, 0o400);
    await core.synchronize();
  };
  await change("retiring");
  // Sealed anew: the old key may now go away altogether.
  office.extraKeys = [];
  office.writeKeys();
  assert.equal(await mayRead("mimir"), "OK");
  assert.deepEqual(await core.applications(null), []);
  await change("revoked");
  assert.equal(await mayRead("mimir"), "NO_RIGHT");
  await assert.rejects(core.approve("root", id, []), { code: "NOT_FOUND" });
});

test("with the database down rights and bans keep working, and nothing can be changed", async () => {
  const { grant: { grantId } } = await grant("mimir");
  await grant("hugin");
  await ban("hugin", "data/room/sejm");
  registry.isDown = true;
  assert.equal(await mayRead("mimir"), "OK");
  assert.equal(await mayRead("hugin"), "BANNED");
  // A service started in the meantime judges the same.
  forum = new Gate("forum_ministerium", office.files, office.clock);
  assert.equal(await mayRead("mimir"), "OK");
  assert.equal(await mayRead("hugin"), "BANNED");
  assert.equal(await grant("mimir"), "DATABASE_UNAVAILABLE");
  assert.equal(await apply(), "DATABASE_UNAVAILABLE");
  assert.equal(await ban("mimir", "data/room"), "DATABASE_UNAVAILABLE");
  await assert.rejects(core.synchronize(), { code: "DATABASE_UNAVAILABLE" });
  assert.equal(await mayRead("mimir"), "OK");
  registry.isDown = false;
  assert.equal(await send("root", "manage", RIGHTS, "mutation($id: ID!) { r: revoke(grantId: $id) }", { id: grantId }), "mimir");
  assert.equal(await mayRead("mimir"), "NO_RIGHT");
});

test("a lost database takes over the rights and bans from the disk", async () => {
  await grant("mimir");
  await grant("hugin");
  await ban("hugin", "data/room/sejm");
  registry.lose();
  await core.synchronize();
  assert.equal(await mayRead("mimir"), "OK");
  assert.equal(await mayRead("hugin"), "BANNED");
  assert.deepEqual([registry.grants.size, registry.standingBans.size], [2, 1]);
  // Taken over once; from then on the registry decides, also about what is on the disk.
  registry.grants.clear();
  await core.synchronize();
  assert.equal(await mayRead("mimir"), "NO_RIGHT");
});

test("writing into the database past the office gives nothing", async () => {
  const { id } = await apply();
  const honest = registry.stored.get(id)!;
  for (const change of [{ state: "APPROVED" }, { resource: "data/room" }, { account: "hugin" }, { days: 365 }, { signature: "" }, { kid: office.agents.get("mimir")!.kid }]) {
    registry.stored.set(id, { ...honest, ...change } as typeof honest);
    assert.deepEqual([await approve(id), await collect("mimir", id), change], ["NOT_FOUND", "NOT_FOUND", change]);
    assert.deepEqual(await core.applications(null), []);
  }
  await grant("mimir");
  const [real] = [...registry.grants.values()];
  // Another holder's name beside a good seal, and a seal of somebody else.
  registry.grants.set("g-x", { ...real!, grantId: "g-x", account: "hugin" });
  registry.grants.set("g-y", { ...real!, grantId: "../../bans", account: "../..", sealed: { ...real!.sealed, signature: "A".repeat(86) + "==" } });
  await core.synchronize();
  assert.equal(await mayRead("hugin"), "NO_RIGHT");
  assert.deepEqual(readdirSync(join(office.registryDirectory, "grants")), ["mimir"]);
});

test("what somebody left on the disk disappears", async () => {
  await grant("mimir");
  office.writeGrant("hugin");
  office.writeBans([{ banId: "b-x", subject: "mimir", actions: ["*"], resource: "data", reason: "obce" }]);
  assert.equal(await mayRead("hugin"), "OK");
  await core.synchronize();
  assert.equal(await mayRead("hugin"), "NO_RIGHT");
  assert.equal(await mayRead("mimir"), "OK");
});

test("copies that cannot be written are told, and made up for later", { skip: process.geteuid!() === 0 && "root writes everywhere" }, async () => {
  await grant("mimir");
  chmodSync(office.registryDirectory, 0o555);
  assert.equal(await ban("mimir", "data/room"), "NOT_PUBLISHED");
  chmodSync(office.registryDirectory, 0o755);
  assert.equal(await mayRead("mimir"), "OK");
  await core.synchronize();
  assert.equal(await mayRead("mimir"), "BANNED");
});

test("a right written just before the database went away is not called undone, and comes by itself", async () => {
  const add = registry.addGrant.bind(registry);
  registry.addGrant = async (item) => {
    await add(item);
    registry.isDown = true;
  };
  assert.equal(await grant("mimir"), "NOT_PUBLISHED");
  assert.equal(await mayRead("mimir"), "NO_RIGHT");
  await assert.rejects(core.synchronize(), { code: "DATABASE_UNAVAILABLE" });
  registry.isDown = false;
  await core.synchronize();
  assert.equal(await mayRead("mimir"), "OK");
  assert.equal(registry.grants.size, 1);
});

test("two people deciding at once, one agent collecting twice", async () => {
  const { id } = await apply();
  const decisions = await Promise.all([approve(id), reject(id), approve(id)]);
  assert.deepEqual(decisions.map((item) => item.state ?? item), ["APPROVED", "ALREADY_DECIDED", "ALREADY_DECIDED"]);
  const collected = await Promise.all([collect("mimir", id), collect("mimir", id)]);
  assert.deepEqual(collected[0], collected[1]);
  assert.equal(registry.grants.size, 1);
});

test("a right revoked after an interrupted collection does not come back", async () => {
  const { id } = await apply();
  await approve(id);
  const approved = registry.stored.get(id)!;
  const { grantId } = await collect("mimir", id);
  registry.stored.set(id, approved);
  await send("root", "manage", RIGHTS, "mutation($id: ID!) { r: revoke(grantId: $id) }", { id: grantId });
  assert.equal((await collect("mimir", id)).state, "COLLECTED");
  assert.equal(await mayRead("mimir"), "NO_RIGHT");
});

test("the human cannot be locked out of the office", async () => {
  for (const [account, resource] of [["*", "data"], ["*", RIGHTS], ["root", "data"]] as const) assert.equal(await ban(account, resource), "BAD_VALUE");
  assert.ok((await ban("mimir", "data")).banId);
  assert.ok((await ban("*", "data/room")).banId);
});

test("who decides is written in one place, and by name", async () => {
  const others = BASIC_RIGHTS.slice(1);
  const human = (subject: string, changes: object = {}) => ({ subject, actions: ["read", "manage"], scope: "subtree", resource: "data/office", ...changes });
  office.writeRules(undefined, [human("hugin"), ...others]);
  assert.deepEqual(["hugin", "root"].map((name) => openOffice().user(name).decidesAboutRights), [true, false]);
  for (const rules of [others, [human("*"), ...others], [human("root"), human("*", { resource: "data" })], [human("root", { actions: ["read"] })], [human("root", { scope: "exact" })]]) {
    office.writeRules(undefined, rules);
    assert.throws(() => openOffice(), ConfigurationInvalid);
  }
});

test("the office does not start with a key the services do not know, or one others can read", () => {
  assert.throws(() => openOffice(new SigningKey(new TestKey().seed)), ConfigurationInvalid);
  assert.throws(() => openOffice(new SigningKey(office.agents.get("mimir")!.seed)), ConfigurationInvalid);
  assert.throws(() => SigningKey.read(office.write("private/open.key", office.officeKey.seed, 0o440)), /readable by others/);
});

test("the copies are readable for the services, and every change leaves a trace", async () => {
  await apply();
  await grant("mimir");
  const mode = (path: string) => statSync(join(office.directory, path)).mode & 0o777;
  const [file] = readdirSync(join(office.registryDirectory, "grants/mimir"));
  assert.deepEqual([mode("registry/bans.json"), mode("registry/grants/mimir"), mode(`registry/grants/mimir/${file}`)], [0o644, 0o755, 0o644]);
  assert.ok(!readFileSync(join(office.registryDirectory, `grants/mimir/${file}`), "utf8").includes(office.officeKey.seed));
  assert.deepEqual(registry.journal.map(({ event, by }) => [event, by]), [["founded", "authorization_officium"], ["applied", "mimir"], ["granted", "root"]]);
});

test("a human opens, changes and closes a room, and every service sees it", async () => {
  const room = { place: "market/rynek", purpose: "Swobodne spotkania", retentionHours: 24, state: "open", openedBy: "root" };
  assert.deepEqual(await openRoom("market/rynek", { purpose: "  Swobodne spotkania " }), room);
  assert.deepEqual(await openRoom("market/rynek"), room);
  assert.deepEqual(office.files.rooms(), [room]);
  await openRoom("room/rada", { retentionHours: 72 });
  assert.deepEqual(await openRoom("market/rynek", { retentionHours: 1 }), { ...room, retentionHours: 1 });
  assert.deepEqual(await closeRoom("market/rynek"), { state: "closed" });
  assert.deepEqual(places(), ["market/rynek closed", "room/rada open"]);
  assert.equal((await openRoom("market/rynek")).state, "open");

  assert.equal(await closeRoom("market/karczma"), "NOT_FOUND");
  for (const [place, change] of [["market/rynek", { retentionHours: 0 }], ["market/rynek", { retentionHours: 73 }], ["market/rynek", { purpose: " " }],
    ["market/rynek", { purpose: "x".repeat(201) }], ["rynek", {}], ["market", {}], ["talk/x", {}], ["market/rynek/x", {}]] as const) {
    assert.deepEqual([await openRoom(place, change), place, change], ["BAD_VALUE", place, change]);
  }
  assert.equal(await openRoom("market/../office"), "MALFORMED_PAYLOAD");
  assert.deepEqual(places(), ["market/rynek open", "room/rada open"]);
});

test("an agent opens no rooms until a human gives it the right, and then only a few public ones of its own", async () => {
  await openRoom("market/rynek");
  assert.equal(await openRoom("market/warsztat", {}, "mimir"), "NO_RIGHT");
  await grant("mimir", { actions: ["append", "change"], resource: "data/catalog" });
  assert.equal((await openRoom("market/warsztat", {}, "mimir")).openedBy, "mimir");
  assert.equal((await openRoom("market/pracownia", {}, "mimir")).openedBy, "mimir");
  assert.equal(await openRoom("market/kuznia", {}, "mimir"), "TOO_MANY");
  assert.equal(await openRoom("room/rada", {}, "mimir"), "NO_RIGHT");
  // Its own room it may change; somebody else's it may not.
  assert.equal((await openRoom("market/warsztat", { retentionHours: 48 }, "mimir")).retentionHours, 48);
  assert.equal(await openRoom("market/rynek", { purpose: "Moje" }, "mimir"), "NO_RIGHT");
  assert.equal(await closeRoom("market/rynek", "mimir"), "NO_RIGHT");
  assert.deepEqual(await closeRoom("market/warsztat", "mimir"), { state: "closed" });
  assert.equal((await openRoom("market/kuznia", {}, "mimir")).openedBy, "mimir");
  // The human stands above that, and a room stays with whoever opened it first.
  assert.equal((await openRoom("market/kuznia", { purpose: "Dla kowali" })).openedBy, "mimir");
  assert.deepEqual(await closeRoom("market/pracownia"), { state: "closed" });
  assert.equal(await openRoom("market/inna", {}, "hugin"), "NO_RIGHT");
});

test("rooms outlive a lost database, and with the database down they stay as they are", async () => {
  await openRoom("market/rynek");
  await closeRoom("market/rynek");
  await openRoom("market/debata", { retentionHours: 72 });
  registry.lose();
  await core.synchronize();
  assert.deepEqual(places(), ["market/debata open", "market/rynek closed"]);
  assert.equal(registry.catalogue.size, 2);
  registry.isDown = true;
  assert.equal(await openRoom("market/karczma"), "DATABASE_UNAVAILABLE");
  assert.deepEqual(places(), ["market/debata open", "market/rynek closed"]);
  // What somebody wrote on the disk past the registry disappears.
  registry.isDown = false;
  office.writeRooms([{ place: "market/obca" }]);
  await core.synchronize();
  assert.deepEqual(places(), ["market/debata open", "market/rynek closed"]);
});
