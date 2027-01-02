/**
 * The side door of Silva Rerum, on a port that is not published: here it brings every note right after it was written, and
 * again whatever is missing. It shows a password made by the data office, and a note is entered only when its author's
 * signature stands for it, or did before the key was withdrawn: Silva Rerum cannot put words into anybody's mouth.
 */

import { createHash, timingSafeEqual } from "node:crypto";
import express, { type Express, type NextFunction, type Request, type Response } from "express";
import type { Gate } from "shared-auth";
import { flawOf, type Note } from "shared-memory";
import { OperationError } from "shared-service";
import { entryOf } from "./entry.ts";
import type { Registers } from "./registers.ts";
import type { Words } from "./words.ts";

const BODY_LIMIT = "8mb";

export function createFeed(registers: Registers, words: Words, gate: Pick<Gate, "openRecord">, password: string): Express {
  if (password === "") throw new Error("The feed needs a password");
  const app = express();
  app.disable("x-powered-by");
  app.use((request, response, next) => {
    if (isSame(request.header("authorization") ?? "", `Bearer ${password}`)) next();
    else response.status(403).json({ code: "FORBIDDEN" });
  });
  app.use(express.json({ limit: BODY_LIMIT }));

  app.post("/progress", answering(async ({ account }: { account: string }) => {
    const { last, messageId } = await registers.progress(account);
    return { last, messageId };
  }));
  app.post("/forget", answering(async ({ account }: { account: string }) => void await registers.forget(account)));
  /** Oldest first. What is there already is passed over. */
  app.post("/enter", answering(async ({ account, notes }: { account: string; notes: Note[] }) => {
    for (const note of notes) {
      // A key withdrawn since then does not take the note out: whoever reads the lists is told about it.
      const flaw = flawOf(gate, account, "note", note);
      if (flaw === null || flaw === "KEY_REVOKED") await registers.enter(account, entryOf(note, words));
      else {
        console.warn(`[feed] note ${note.id} of ${account} stays out of the lists: code=${flaw}`);
        await registers.skip(account, note.id, note.messageId);
      }
    }
  }));
  app.use((error: unknown, _request: Request, response: Response, _next: NextFunction) => {
    const status = (error as { status?: number }).status ?? 500;
    if (error instanceof OperationError) return void response.status(503).json({ code: error.code });
    if (status === 500) console.error("[feed] failed", error);
    response.status(status).json({ code: "FAILED" });
  });
  return app;
}

function answering<T>(answer: (body: T) => Promise<unknown>) {
  return (request: Request, response: Response, next: NextFunction): void => {
    answer(request.body as T).then((result) => response.json(result ?? {}), next);
  };
}

function isSame(given: string, expected: string): boolean {
  const [one, other] = [given, expected].map((text) => createHash("sha256").update(text).digest());
  return timingSafeEqual(one!, other!);
}
