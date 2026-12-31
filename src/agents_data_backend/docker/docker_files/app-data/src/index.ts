/** Lasting data of the agents, today their letters. */

import { systemClock } from "shared-auth";
import { createGate, createService, run, setting } from "shared-service";
import { operations, schema } from "./api.ts";
import { MongoLetters } from "./letters.ts";

const SERVICE = "app-data";
const CHECK_EVERY_MS = 5_000;

const letters = new MongoLetters(setting("MONGO_URL", "mongodb://localhost:27017/appdb"));
const check = () => letters.check().catch((error) => console.error(`[${SERVICE}] the database does not answer: ${error.message}`));
void check();
setInterval(check, CHECK_EVERY_MS);

const gate = createGate(SERVICE);
const app = createService({ gate, schema, operations: operations(letters, gate, systemClock), health: () => ({ mongodb: letters.isAnswering }) });
run(SERVICE, app, Number(process.env.PORT ?? 3000), () => letters.close());
