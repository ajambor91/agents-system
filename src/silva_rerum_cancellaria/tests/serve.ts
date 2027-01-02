/** The real service with notes in memory, for tests in other languages; see authorization_officium/tests/serve.ts. */

import { existsSync, readFileSync } from "node:fs";
import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { setTimeout as wait } from "node:timers/promises";
import { Gate, OfficeFiles, systemClock } from "shared-auth";
import { createService } from "shared-service";
import { operations, schema } from "../src/api.ts";
import { HttpLists } from "../src/http-lists.ts";
import { Lister } from "../src/lister.ts";
import { MemoryDomains } from "./memory-domains.ts";
import { MemoryNotes } from "./memory-notes.ts";

const directory = process.argv[2]!;
const gate = new Gate("silva_rerum_cancellaria", new OfficeFiles({ publicDirectory: join(directory, "public"), registryDirectory: join(directory, "registry") }));
const notes = new MemoryNotes();
const domains = new MemoryDomains();
// Metrica Regni, when the test has it as well, tells here where its side door is.
const door = join(directory, "metrica.url");
if (process.argv.includes("metrica_regni_cancellaria")) while (!existsSync(door)) await wait(20);
const lister = new Lister(notes, new HttpLists(existsSync(door) ? readFileSync(door, "utf8") : "http://127.0.0.1:1", "haslo"));
const app = createService({ gate, schema, operations: operations(notes, domains, lister, gate, systemClock), health: () => ({}) });
const server = app.listen(0, "127.0.0.1", () => console.log((server.address() as AddressInfo).port));
process.stdin.resume().on("end", () => process.exit(0));
