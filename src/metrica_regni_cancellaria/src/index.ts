/** Metrica Regni: lists, indexes and searching of what Silva Rerum keeps. It holds no text, and it can be made anew at any time. */

import { Redis } from "shared-redis";
import { createGate, createService, officeFiles, run, setting } from "shared-service";
import { operations, schema } from "./api.ts";
import { createFeed } from "./feed.ts";
import { RedisRegisters } from "./redis-registers.ts";
import { Words } from "./words.ts";

const SERVICE = "metrica_regni_cancellaria";
const CHECK_EVERY_MS = 5_000;

const redis = new Redis(setting("REDIS_URL", "redis://localhost:6381"), {
  silent: { code: "LISTS_UNAVAILABLE", message: "Spisy pamięci nie odpowiadają; same notatki są bezpieczne" },
  full: "W spisach nie ma już miejsca",
});
setInterval(() => redis.check().catch(() => undefined), CHECK_EVERY_MS);

const words = new Words(setting("WORDS_DIR", "words"));
const gate = createGate(SERVICE, officeFiles());
const registers = new RedisRegisters(redis);
const app = createService({ gate, schema, operations: operations(registers, words, gate), health: () => ({ redis: redis.isAnswering }) });
const feed = createFeed(registers, words, gate, setting("FEED_PASSWORD", "")).listen(Number(process.env.FEED_PORT ?? 3105));
run(SERVICE, app, Number(process.env.PORT ?? 3005), async () => {
  feed.close();
  feed.closeAllConnections();
  await redis.close();
});
