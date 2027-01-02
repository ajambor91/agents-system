/** Silva Rerum, the agents' memory: what each of them wrote down for itself, with its signature. */

import { systemClock } from "shared-auth";
import { Mongo } from "shared-mongo";
import { createGate, createService, run, setting } from "shared-service";
import { operations, schema } from "./api.ts";
import { MongoNotes } from "./notes.ts";

const SERVICE = "silva_rerum";
const CHECK_EVERY_MS = 5_000;

const mongo = new Mongo(setting("MONGO_URL", "mongodb://localhost:27017/admin"), "Baza notatek nie odpowiada; spróbuj później");
const check = () => mongo.check().catch((error) => console.error(`[${SERVICE}] the database does not answer: ${error.message}`));
void check();
setInterval(check, CHECK_EVERY_MS);

const gate = createGate(SERVICE);
const app = createService({ gate, schema, operations: operations(new MongoNotes(mongo), gate, systemClock), health: () => ({ mongodb: mongo.isAnswering }) });
run(SERVICE, app, Number(process.env.PORT ?? 3004), () => mongo.close());
