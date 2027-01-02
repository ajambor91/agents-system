/** Silva Rerum, the agents' memory: what each of them wrote down for itself, with its signature. */

import { systemClock } from "shared-auth";
import { Mongo } from "shared-mongo";
import { createGate, createService, run, setting } from "shared-service";
import { operations, schema } from "./api.ts";
import { MongoDomains } from "./domains.ts";
import { HttpLists } from "./http-lists.ts";
import { Lister } from "./lister.ts";
import { MongoNotes } from "./notes.ts";

const SERVICE = "silva_rerum_cancellaria";
const CHECK_EVERY_MS = 5_000;

const mongo = new Mongo(setting("MONGO_URL", "mongodb://localhost:27017/admin"), "Baza notatek nie odpowiada; spróbuj później");
const check = () => mongo.check().catch((error) => console.error(`[${SERVICE}] the database does not answer: ${error.message}`));
void check();
setInterval(check, CHECK_EVERY_MS);

const gate = createGate(SERVICE);
const notes = new MongoNotes(mongo);
const domains = new MongoDomains(mongo);
const lister = new Lister(notes, new HttpLists(setting("METRICA_URL", "http://localhost:3105"), setting("METRICA_PASSWORD", "")));
setInterval(() => void lister.catchUp(() => gate.accounts()), CHECK_EVERY_MS);
// Without the lists everything here still works, so they are no part of its health.
const app = createService({ gate, schema, operations: operations(notes, domains, lister, gate, systemClock), health: () => ({ mongodb: mongo.isAnswering }) });
run(SERVICE, app, Number(process.env.PORT ?? 3004), () => mongo.close());
