/** The data office: who may do what in the services behind Node.js. */

import { join } from "node:path";
import { OfficeFiles, systemClock } from "shared-auth";
import { Mongo } from "shared-mongo";
import { createGate, createService, run, setting } from "shared-service";
import { operations, schema } from "./api.ts";
import { DiskCopies } from "./copies.ts";
import { Office } from "./office.ts";
import { MongoRegistry } from "./registry.ts";
import { SigningKey } from "./signing-key.ts";

const SERVICE = "authorization_officium";
const SYNCHRONIZE_EVERY_MS = 30_000;
const publicDirectory = process.env.OFFICE_PUBLIC_DIR ?? "/office/public";
const registryDirectory = process.env.OFFICE_REGISTRY_DIR ?? "/office/registry";
const privateDirectory = process.env.OFFICE_PRIVATE_DIR ?? "/office/private";

// The copies first: they create the empty files the gate reads.
const copies = new DiskCopies(registryDirectory);
const mongo = new Mongo(setting("MONGO_URL", "mongodb://localhost:27017/office"),
  "Baza urzędu nie odpowiada: nadane prawa i zakazy działają dalej, ale niczego nie można teraz zmienić");
const office = new Office({
  files: new OfficeFiles({ publicDirectory, registryDirectory }), registry: new MongoRegistry(mongo), copies, readKey: () => SigningKey.read(join(privateDirectory, "office.key")), clock: systemClock,
});
const synchronize = () => office.synchronize().catch((error) => console.error(`[${SERVICE}] cannot synchronize: ${error.message}`));
void synchronize();
setInterval(synchronize, SYNCHRONIZE_EVERY_MS);

const app = createService({ gate: createGate(SERVICE), schema, operations: operations(office), health: () => ({ registry: mongo.isAnswering }) });
run(SERVICE, app, Number(process.env.PORT ?? 3003), () => mongo.close());
