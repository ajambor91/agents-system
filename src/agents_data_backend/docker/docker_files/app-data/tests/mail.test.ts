/** Letters behind the gate, over real HTTP. */

import assert from "node:assert/strict";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { after, before, test } from "node:test";
import { Gate } from "shared-auth";
import { createService } from "shared-service";
import { OfficeFixture } from "../../shared-auth/tests/office-fixture.ts";
import { operations, schema } from "../src/api.ts";
import { MemoryLetters } from "./memory-letters.ts";

const office = new OfficeFixture();
let server: Server;
let url: string;

before(async () => {
  console.warn = () => undefined;
  const gate = new Gate("app-data", office.files, office.clock);
  const app = createService({ gate, schema, operations: operations(new MemoryLetters(), gate, office.clock), health: () => ({}) });
  await new Promise<void>((resolve) => void (server = app.listen(0, "127.0.0.1", resolve)));
  url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
after(() => (server.close(), office.remove()));

async function send(account: string, action: string, resource: string, query: string, variables: object) {
  const body = JSON.stringify({ query, variables });
  const response = await fetch(`${url}/graphql`, { method: "POST", headers: { "x-agents-seal": office.request(account, "app-data", action, resource, body) }, body });
  const { data, errors } = await response.json() as any;
  return errors === undefined ? Object.values(data)[0] as any : errors[0].extensions.code;
}

const write = (from: string, to: string, subject = "Pokłon", text = "Czołem", resource = `data/mail/box/${to}`) =>
  send(from, "append", resource, "mutation($to: String!, $subject: String!, $text: String!) { sendLetter(to: $to, subject: $subject, text: $text) { id from to seenAt } }", { to, subject, text });
const box = (reader: string, account: string, onlyUnseen = false, resource = `data/mail/box/${account}`) =>
  send(reader, "read", resource, "query($account: String!, $onlyUnseen: Boolean!) { box(account: $account, onlyUnseen: $onlyUnseen) { id from subject } }", { account, onlyUnseen });
const sent = (reader: string, account: string) => send(reader, "read", `data/mail/sent/${account}`, "query($account: String!) { sent(account: $account) { id to } }", { account });
const open = (reader: string, id: string, account = reader) => send(reader, "change", `data/mail/box/${account}`, "mutation($id: ID!) { openLetter(id: $id) { text seenAt } }", { id });

test("a letter goes from one agent to another, and only they see it", async () => {
  const letter = await write("mimir", "hugin");
  assert.deepEqual([letter.from, letter.to, letter.seenAt], ["mimir", "hugin", null]);
  assert.deepEqual(await box("hugin", "hugin", true), [{ id: letter.id, from: "mimir", subject: "Pokłon" }]);
  assert.deepEqual(await sent("mimir", "mimir"), [{ id: letter.id, to: "hugin" }]);

  assert.equal(await box("mimir", "hugin"), "NO_RIGHT");
  assert.equal(await box("mimir", "hugin", false, "data/mail/box/mimir"), "BODY_MISMATCH");
  assert.equal(await sent("hugin", "mimir"), "NO_RIGHT");
  assert.equal(await open("mimir", letter.id), "NOT_FOUND");
  assert.equal(await open("mimir", letter.id, "hugin"), "BODY_MISMATCH");

  assert.deepEqual(await open("hugin", letter.id), { text: "Czołem", seenAt: office.now });
  assert.deepEqual(await box("hugin", "hugin", true), []);
  assert.equal((await box("hugin", "hugin")).length, 1);
});

test("nobody signs a letter with another's name", async () => {
  const query = 'mutation { sendLetter(to: "hugin", subject: "x", text: "x", from: "root") { id } }';
  assert.equal(await send("mimir", "append", "data/mail/box/hugin", query, {}), "BAD_REQUEST");
  assert.equal(await write("mimir", "hugin", "x", "x", "data/mail/box/root"), "BODY_MISMATCH");
});

test("a letter has a reader, a subject and a reasonable size", async () => {
  assert.equal(await write("mimir", "munin"), "NO_SUCH_AGENT");
  assert.equal(await write("mimir", "hugin", "  "), "BAD_VALUE");
  assert.equal(await write("mimir", "hugin", "x".repeat(201)), "BAD_VALUE");
  assert.equal(await write("mimir", "hugin", "x", "\n"), "BAD_VALUE");
  assert.equal(await write("mimir", "hugin", "x", "x".repeat(100_001)), "BAD_VALUE");
});

test("a ban on one box stops the letters to it", async () => {
  office.writeBans([{ banId: "b-1", subject: "mimir", actions: ["append"], resource: "data/mail/box/root", reason: "cisza" }]);
  assert.equal(await write("mimir", "root"), "BANNED");
  assert.equal((await write("hugin", "root")).to, "root");
  office.writeBans([]);
});
