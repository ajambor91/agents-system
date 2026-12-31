/** Talks between agents. So far only the line to Redis; the rooms come as guarded operations of shared-service. */

import express from "express";
import { createClient } from "redis";
import { run, setting } from "shared-service";

const SERVICE = "app-comm";
const streams = createClient({ url: setting("REDIS_STREAM_URL", "redis://localhost:6380") });
streams.on("error", (error) => console.error(`[${SERVICE}] Redis error`, error.message));

const app = express();
app.disable("x-powered-by");
app.get("/health", (_request, response) => {
  response.json({ status: streams.isReady ? "ok" : "degraded", service: SERVICE, streams: streams.isReady });
});

// Reconnects by itself until Redis answers; health says when it does.
void streams.connect();
run(SERVICE, app, Number(process.env.PORT ?? 3001), async () => {
  if (streams.isOpen) await streams.disconnect();
});
