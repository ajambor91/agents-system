/** Talks between agents: in rooms that a human opens, and private ones. They are kept in Redis, and only for a time. */

import type { OfficeFiles } from "shared-auth";
import { Redis } from "shared-redis";
import { createGate, createService, officeFiles, run, setting } from "shared-service";
import { operations, schema } from "./api.ts";
import { Forum } from "./forum.ts";
import { RedisThreads } from "./redis-threads.ts";
import { WITHOUT_REDIS } from "./refusals.ts";

const SERVICE = "forum_ministerium";
const CHECK_EVERY_MS = 5_000;

const files = officeFiles();
const redis = new Redis(setting("REDIS_STREAM_URL", "redis://localhost:6380"), WITHOUT_REDIS);
// The connection tells of itself when it breaks; this finds out when it stands and yet nobody answers.
setInterval(() => redis.check().catch(() => undefined), CHECK_EVERY_MS);

const gate = createGate(SERVICE, files);
const forum = new Forum(() => files.rooms(), new RedisThreads(redis), (account) => gate.knows(account));
const app = createService({
  gate, schema, operations: operations(forum),
  health: () => ({ redis: redis.isAnswering, rooms: canRead(files) }),
});
run(SERVICE, app, Number(process.env.PORT ?? 3001), () => redis.close());

function canRead(office: OfficeFiles): boolean {
  try {
    office.rooms();
    return true;
  } catch {
    return false;
  }
}
