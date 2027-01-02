/** The real service with registers in memory, for tests in other languages; see authorization_officium/tests/serve.ts. */

import { renameSync, writeFileSync } from "node:fs";
import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { Gate, OfficeFiles } from "shared-auth";
import { createService } from "shared-service";
import { operations, schema } from "../src/api.ts";
import { createFeed } from "../src/feed.ts";
import { Words } from "../src/words.ts";
import { MemoryRegisters } from "./memory-registers.ts";

const directory = process.argv[2]!;
const gate = new Gate("metrica_regni_cancellaria", new OfficeFiles({ publicDirectory: join(directory, "public"), registryDirectory: join(directory, "registry") }));
const words = new Words(join(import.meta.dirname, "../words"));
const registers = new MemoryRegisters();
const portOf = (server: { address(): unknown }) => (server.address() as AddressInfo).port;
// Silva Rerum waits for this file, which therefore appears whole.
const feed = createFeed(registers, words, gate, "haslo").listen(0, "127.0.0.1", () => {
  const door = join(directory, "metrica.url");
  writeFileSync(`${door}.new`, `http://127.0.0.1:${portOf(feed)}`);
  renameSync(`${door}.new`, door);
});
const app = createService({ gate, schema, operations: operations(registers, words, gate), health: () => ({}) });
const server = app.listen(0, "127.0.0.1", () => console.log(portOf(server)));
process.stdin.resume().on("end", () => process.exit(0));
