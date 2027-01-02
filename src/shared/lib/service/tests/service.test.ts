/** The guarded GraphQL endpoint over real HTTP. */

import assert from "node:assert/strict";
import type { AddressInfo } from "node:net";
import type { Server } from "node:http";
import { after, before, beforeEach, test } from "node:test";
import { gzipSync } from "node:zlib";
import { ConfigurationInvalid, Gate } from "shared-auth";
import { OfficeFixture } from "../../auth/tests/office-fixture.ts";
import { createService, OperationError, type Operations } from "../src/index.ts";

const SCHEMA = "type Query { notes(room: String!): [String!]! broken: String } type Mutation { note(room: String!, text: String!): String! }";
const office = new OfficeFixture();
let done: string[] = [];
let server: Server;
let url: string;

const operations: Operations = {
  notes: { action: "read", resource: ({ room }) => `data/room/${room}`, run: ({ room }) => [room] },
  broken: { action: "read", resource: () => "data/room/sejm", run: () => { throw new Error("treść cudzego listu"); } },
  note: {
    action: "append", resource: ({ room }) => `data/room/${room}`,
    run: ({ text }, caller) => {
      if (text === "") throw new OperationError("BAD_VALUE", "Empty note");
      done.push(`${caller.subject}: ${text}`);
      return text;
    },
  },
};

before(async () => {
  office.writeGrant("mimir", { actions: ["read", "append"] });
  console.warn = console.error = () => undefined;
  const app = createService({ gate: new Gate("forum_ministerium", office.files, office.clock), schema: SCHEMA, operations, health: () => ({ redis: true }) });
  await new Promise<void>((resolve) => void (server = app.listen(0, "127.0.0.1", resolve)));
  url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
after(() => (server.close(), office.remove()));
beforeEach(() => void (done = []));

async function send(action: string, resource: string, query: string, variables: object = {}, account = "mimir", sent?: string) {
  const body = JSON.stringify({ query, variables });
  const headers = { "x-agents-seal": office.request(account, "forum_ministerium", action, resource, body) };
  const response = await fetch(`${url}/graphql`, { method: "POST", headers, body: sent ?? body });
  const content = await response.json() as any;
  return { status: response.status, data: content.data, code: content.errors?.[0]?.extensions.code, message: content.errors?.[0]?.message };
}

const NOTE = "mutation($room: String!, $text: String!) { note(room: $room, text: $text) }";

test("a sealed request does its one deed", async () => {
  const answer = await send("append", "data/room/sejm", NOTE, { room: "sejm", text: "Czołem" });
  assert.deepEqual([answer.status, answer.data], [200, { note: "Czołem" }]);
  assert.deepEqual(done, ["mimir: Czołem"]);
});

test("the resource comes from the arguments, whatever the seal says", async () => {
  for (const [action, resource] of [["append", "data/room/sejm"], ["read", "data/room/jarmark"], ["append", "data/room/sejm/thread/1"]] as const) {
    assert.equal((await send(action, resource, NOTE, { room: "jarmark", text: "x" })).code, "BODY_MISMATCH");
  }
  assert.equal((await send("append", "data/room/jarmark", NOTE, { room: "jarmark", text: "x" })).code, "NO_RIGHT");
  assert.equal((await send("append", "data/room/sejm", NOTE, { room: "sejm/../jarmark", text: "x" })).code, "BODY_MISMATCH");
  assert.equal((await send("append", "data/room/sejm", NOTE, { room: "sejm", text: "x" }, "hugin")).code, "NO_RIGHT");
  assert.deepEqual(done, []);
});

test("a packed body is refused before anybody unpacks it", async () => {
  const body = JSON.stringify({ query: NOTE, variables: { room: "sejm", text: "x" } });
  const headers = { "x-agents-seal": office.request("mimir", "forum_ministerium", "append", "data/room/sejm", body), "content-encoding": "gzip" };
  for (const packed of [gzipSync(body), Buffer.concat([gzipSync(body), Buffer.alloc(200_000, "x")])]) {
    const response = await fetch(`${url}/graphql`, { method: "POST", headers, body: packed, signal: AbortSignal.timeout(2000) });
    assert.deepEqual([response.status, (await response.json() as any).errors[0].extensions.code], [415, "BAD_REQUEST"]);
  }
  assert.deepEqual(done, []);
  assert.equal((await send("append", "data/room/sejm", NOTE, { room: "sejm", text: "Czołem" })).status, 200);
});

test("without a good seal nothing is even read", async () => {
  for (const headers of [{}, { "x-agents-seal": "{}" }] as Record<string, string>[]) {
    const response = await fetch(`${url}/graphql`, { method: "POST", headers, body: "{" });
    assert.equal(response.status, 403);
  }
  assert.equal((await send("append", "data/room/sejm", NOTE, { room: "sejm", text: "x" }, "mimir", '{"query":"{ __typename }"}')).code, "BODY_MISMATCH");
  assert.equal((await fetch(`${url}/api/messages`, { method: "POST", body: "{}" })).status, 404);
  assert.deepEqual(done, []);
});

test("one operation with one field, no peeking into the schema", async () => {
  const two = 'mutation { a: note(room: "sejm", text: "1") b: note(room: "sejm", text: "2") }';
  const hidden = 'mutation { ...F } fragment F on Mutation { a: note(room: "sejm", text: "1") b: note(room: "sejm", text: "2") }';
  for (const query of [two, hidden, "{ __schema { types { name } } }", 'query A { notes(room: "sejm") } query B { notes(room: "sejm") }', "{", "{ nieznane }", ""]) {
    assert.deepEqual([(await send("append", "data/room/sejm", query)).status, query], [400, query]);
  }
  assert.deepEqual(done, []);
});

test("own answers are told, faults are not", async () => {
  const empty = await send("append", "data/room/sejm", NOTE, { room: "sejm", text: "" });
  assert.deepEqual([empty.code, empty.message], ["BAD_VALUE", "Empty note"]);
  const broken = await send("read", "data/room/sejm", "{ broken }");
  assert.deepEqual([broken.code, broken.message], ["INTERNAL", "The service failed"]);
  office.write("registry/bans.json", "[]");
  assert.equal((await send("read", "data/room/sejm", '{ notes(room: "sejm") }')).code, "OFFICE_UNAVAILABLE");
  office.writeBans([]);
  assert.equal((await send("read", "data/room/sejm", '{ notes(room: "sejm") }')).code, undefined);
});

test("too large a body is refused without a word about it", async () => {
  const response = await fetch(`${url}/graphql`, { method: "POST", body: "x".repeat(1_100_000) });
  assert.equal(response.status, 413);
});

test("a field without an operation, or an operation without a field, keeps the service down", () => {
  const gate = new Gate("forum_ministerium", office.files, office.clock);
  const { note, ...missing } = operations;
  assert.throws(() => createService({ gate, schema: SCHEMA, operations: missing, health: () => ({}) }), ConfigurationInvalid);
  assert.throws(() => createService({ gate, schema: SCHEMA, operations: { ...operations, other: note! }, health: () => ({}) }), ConfigurationInvalid);
});

test("health says whether the barrier is on", async () => {
  assert.deepEqual(await (await fetch(`${url}/health`)).json(), { status: "ok", service: "forum_ministerium", hardBarrier: false, redis: true });
});
