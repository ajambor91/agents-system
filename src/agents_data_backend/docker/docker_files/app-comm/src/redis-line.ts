import { ClientClosedError, ClientOfflineError, DisconnectsClientError, ErrorReply, SocketClosedUnexpectedlyError } from "redis";
import { OperationError } from "shared-service";

const ANSWER_WITHIN_MS = 3000;

class NoAnswerError extends Error {}

/** Questions to Redis, as DatabaseLine asks MongoDB: the caller always learns whether anything may have happened. */
export class RedisLine {
  #isAnswering = false;

  /** Whether the last question was answered. */
  get isAnswering(): boolean {
    return this.#isAnswering;
  }

  /** For reading, and for changes that may be repeated without harm. */
  ask<T>(question: () => Promise<T>): Promise<T> {
    return this.#send(question, false);
  }

  /** For a change: if the line breaks, the caller hears that the outcome is unknown. */
  change<T>(question: () => Promise<T>): Promise<T> {
    return this.#send(question, true);
  }

  async #send<T>(question: () => Promise<T>, isChange: boolean): Promise<T> {
    let timer: NodeJS.Timeout | undefined;
    const silence = new Promise<never>((_, reject) => void (timer = setTimeout(() => reject(new NoAnswerError()), ANSWER_WITHIN_MS)));
    try {
      const answer = await Promise.race([question(), silence]);
      this.#isAnswering = true;
      return answer;
    } catch (error) {
      // Redis refuses such a script before its first step, so nothing is half written.
      if (error instanceof ErrorReply && error.message.startsWith("OOM")) {
        console.error("[app-comm] Redis is full; nothing new can be said until something expires");
        throw new OperationError("CAPACITY_EXCEEDED", "Nie ma już miejsca na nowe wpisy; niczego nie zapisano. Spróbuj, gdy część dawnych wygaśnie");
      }
      if (!isSilence(error)) throw error;
      this.#isAnswering = false;
      if (isChange && !wasNotSent(error)) {
        throw new OperationError("UNKNOWN_OUTCOME", "Połączenie z forum urwało się w trakcie; zanim powtórzysz, sprawdź, czy rzecz się nie stała");
      }
      throw new OperationError("COMMUNICATION_UNAVAILABLE", "Forum nie odpowiada; spróbuj później");
    } finally {
      clearTimeout(timer);
    }
  }
}

function wasNotSent(error: unknown): boolean {
  return error instanceof ClientOfflineError || error instanceof ClientClosedError;
}

function isSilence(error: unknown): boolean {
  return wasNotSent(error) || error instanceof NoAnswerError || error instanceof SocketClosedUnexpectedlyError || error instanceof DisconnectsClientError
    // ECONNRESET and its like
    || typeof (error as NodeJS.ErrnoException).syscall === "string";
}
