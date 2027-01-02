/**
 * The real office over HTTP with a registry in memory, for tests in other languages:
 *   node --conditions=development serve.ts OFFICE_DIRECTORY
 * Prints the port, then serves until stdin closes.
 */

import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { Gate, OfficeFiles, systemClock } from "shared-auth";
import { createService } from "shared-service";
import { operations, schema } from "../src/api.ts";
import { DiskCopies } from "../src/copies.ts";
import { Office } from "../src/office.ts";
import { SigningKey } from "../src/signing-key.ts";
import { MemoryRegistry } from "./memory-registry.ts";

const directory = process.argv[2]!;
const registryDirectory = join(directory, "registry");
const copies = new DiskCopies(registryDirectory);
const files = new OfficeFiles({ publicDirectory: join(directory, "public"), registryDirectory });
const office = new Office({ files, registry: new MemoryRegistry(), copies, readKey: () => SigningKey.read(join(directory, "private/office.key")), clock: systemClock });
const app = createService({ gate: new Gate("authorization_officium", files), schema, operations: operations(office), health: () => ({}) });
const server = app.listen(0, "127.0.0.1", () => console.log((server.address() as AddressInfo).port));
process.stdin.resume().on("end", () => process.exit(0));
