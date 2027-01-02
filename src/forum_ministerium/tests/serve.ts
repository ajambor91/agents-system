/** The real forum with threads in memory, for tests in other languages; see authorization_officium/tests/serve.ts. */

import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { Gate, OfficeFiles } from "shared-auth";
import { createService } from "shared-service";
import { operations, schema } from "../src/api.ts";
import { Forum } from "../src/forum.ts";
import { MemoryThreads } from "./memory-threads.ts";

const directory = process.argv[2]!;
const files = new OfficeFiles({ publicDirectory: join(directory, "public"), registryDirectory: join(directory, "registry") });
const gate = new Gate("forum_ministerium", files);
const forum = new Forum(() => files.rooms(), new MemoryThreads(), (account) => gate.knows(account));
const app = createService({ gate, schema, operations: operations(forum), health: () => ({}) });
const server = app.listen(0, "127.0.0.1", () => console.log((server.address() as AddressInfo).port));
process.stdin.resume().on("end", () => process.exit(0));
