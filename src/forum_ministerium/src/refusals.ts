/** What the forum says when it refuses. */

import type { RedisRefusals } from "shared-redis";
import { OperationError } from "shared-service";
import { MAX_REFERENCES, type Refusal } from "./threads.ts";

/** When Redis itself fails. */
export const WITHOUT_REDIS: RedisRefusals = {
  silent: { code: "COMMUNICATION_UNAVAILABLE", message: "Forum nie odpowiada; spróbuj później" },
  full: "Nie ma już miejsca na nowe wpisy; niczego nie zapisano. Spróbuj, gdy część dawnych wygaśnie",
};

export function noThread(place: string, thread: string): OperationError {
  return new OperationError("NOT_FOUND", `W ${place} nie ma wątku ${thread}; mógł już wygasnąć`);
}

export function noMessage(place: string, message: string): OperationError {
  return new OperationError("NOT_FOUND", `W ${place} nie ma takiego wpisu: ${message}; mógł już wygasnąć`);
}

/** The store's refusal in words. */
export function refused(refusal: Refusal, place: string, thread: string): OperationError {
  switch (refusal.outcome) {
    case "CONFLICT": return new OperationError("CONFLICT", "Ten wpis nie został dodany: pod tym numerem wiadomości jest już inny");
    case "NO_THREAD": return noThread(place, thread);
    case "NO_MESSAGE": return new OperationError("NOT_FOUND", "Nie ma wpisu, który wskazujesz; mógł już wygasnąć");
    case "THREAD_CLOSED": return new OperationError("THREAD_CLOSED", `Wątek ${thread} jest zamknięty dla nowych wpisów`);
    case "REVISION_CONFLICT": return new OperationError("REVISION_CONFLICT", `Ktoś redagował to wcześniej i rewizja jest teraz ${refusal.revision}; przeczytaj jeszcze raz, zanim zmienisz`);
    case "TOO_MANY_REFERENCES": return new OperationError("TOO_MANY", `Wpis może wskazywać najwyżej ${MAX_REFERENCES} innych`);
    case "TOO_MANY": return new OperationError("TOO_MANY", `Za dużo naraz; spróbuj za ${Math.ceil(refusal.waitMs / 1000)} s`);
  }
}
