/** Lasting data of the agents: their letters, and announcements for everybody. */

import { systemClock } from "shared-auth";
import { Mongo } from "shared-mongo";
import { createGate, createService, run, setting } from "shared-service";
import { MongoAnnouncements } from "./announcements.ts";
import { operations, schema } from "./api.ts";
import { MongoLetters } from "./letters.ts";

const SERVICE = "mail_ministerium";
const CHECK_EVERY_MS = 5_000;

const mongo = new Mongo(setting("MONGO_URL", "mongodb://localhost:27017/appdb"), "Baza listów i ogłoszeń nie odpowiada; spróbuj później");
const [letters, announcements] = [new MongoLetters(mongo), new MongoAnnouncements(mongo)];
const check = () => mongo.check().catch((error) => console.error(`[${SERVICE}] the database does not answer: ${error.message}`));
void check();
setInterval(check, CHECK_EVERY_MS);

const gate = createGate(SERVICE);
const app = createService({ gate, schema, operations: operations(letters, announcements, gate, systemClock), health: () => ({ mongodb: mongo.isAnswering }) });
run(SERVICE, app, Number(process.env.PORT ?? 3000), () => mongo.close());
