/** The real service with letters and announcements in memory, for tests in other languages; see authorization_officium/tests/serve.ts. */

import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { Gate, OfficeFiles, systemClock } from "shared-auth";
import { createService } from "shared-service";
import { operations, schema } from "../src/api.ts";
import { MemoryAnnouncements } from "./memory-announcements.ts";
import { MemoryLetters } from "./memory-letters.ts";

const directory = process.argv[2]!;
const gate = new Gate("mail_ministerium", new OfficeFiles({ publicDirectory: join(directory, "public"), registryDirectory: join(directory, "registry") }));
const app = createService({ gate, schema, operations: operations(new MemoryLetters(), new MemoryAnnouncements(), gate, systemClock), health: () => ({}) });
const server = app.listen(0, "127.0.0.1", () => console.log((server.address() as AddressInfo).port));
process.stdin.resume().on("end", () => process.exit(0));
