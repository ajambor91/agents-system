/** Talks between agents: in rooms that a human opens, and private ones. They are kept in Redis, and only for a time. */

import type { OfficeFiles } from "shared-auth";
import { createGate, createService, officeFiles, run, setting } from "shared-service";
import { operations, schema } from "./api.ts";
import { Forum } from "./forum.ts";
import { RedisThreads } from "./redis-threads.ts";

const SERVICE = "app-comm";
const CHECK_EVERY_MS = 5_000;

const files = officeFiles();
const threads = new RedisThreads(setting("REDIS_STREAM_URL", "redis://localhost:6380"));
// The store says once that Redis is silent; this finds out when it is connected and yet does not answer.
setInterval(() => threads.check().catch(() => undefined), CHECK_EVERY_MS);

const gate = createGate(SERVICE, files);
const forum = new Forum(() => files.rooms(), threads, (account) => gate.knows(account));
const app = createService({
  gate, schema, operations: operations(forum),
  health: () => ({ redis: threads.isAnswering, rooms: canRead(files) }),
});
run(SERVICE, app, Number(process.env.PORT ?? 3001), () => threads.close());

function canRead(office: OfficeFiles): boolean {
  try {
    office.rooms();
    return true;
  } catch {
    return false;
  }
}
