import { ClientClosedError, ClientOfflineError, createClient, DisconnectsClientError, ErrorReply, SocketClosedUnexpectedlyError } from "redis";
import { OperationError } from "shared-service";

const ANSWER_WITHIN_MS = 3000;

class NoAnswerError extends Error {}

/** What the caller hears when Redis fails: that depends on what the service keeps there. */
export interface RedisRefusals {
  /** It does not answer, and nothing has happened. */
  readonly silent: { readonly code: string; readonly message: string };
  /** It has no room for anything new, and nothing was written. */
  readonly full: string;
}

/**
 * The one connection of a service. It connects by itself, and again whenever the line breaks. Nothing waits for it:
 * until then every question is refused. The caller always learns whether anything may have happened.
 */
export class Redis {
  /** For commands, each inside ask or change. */
  readonly client: ReturnType<typeof createClient>;
  readonly #refusals: RedisRefusals;
  #isAnswering = false;

  constructor(url: string, refusals: RedisRefusals) {
    this.#refusals = refusals;
    this.client = createClient({ url, disableOfflineQueue: true });
    let isSilent = false;
    this.client.on("ready", () => {
      isSilent = false;
      this.check().catch(() => undefined); // so that health knows at once, not at the next regular check
    });
    this.client.on("error", (error: Error) => {
      if (!isSilent) console.error(`[redis] it does not answer: ${error.message}`);
      isSilent = true;
    });
    void this.client.connect().catch(() => undefined);
  }

  /** Whether the last question was answered. */
  get isAnswering(): boolean {
    return this.#isAnswering;
  }

  /** For reading, and for changes that may be repeated without harm. */
  ask<T>(question: () => Promise<T>): Promise<T> {
    return this.#send(question, false);
  }

  /** For a change that would be made twice when repeated: if the line breaks, the caller hears that the outcome is unknown. */
  change<T>(question: () => Promise<T>): Promise<T> {
    return this.#send(question, true);
  }

  /** One small question, so that health tells the truth before anybody asks for anything. */
  check(): Promise<void> {
    return this.ask(async () => void (await this.client.ping()));
  }

  async close(): Promise<void> {
    if (this.client.isOpen) await this.client.disconnect();
  }

  async #send<T>(question: () => Promise<T>, isChange: boolean): Promise<T> {
    let timer: NodeJS.Timeout | undefined;
    const silence = new Promise<never>((_, reject) => void (timer = setTimeout(() => reject(new NoAnswerError()), ANSWER_WITHIN_MS)));
    try {
      const answer = await Promise.race([question(), silence]);
      this.#isAnswering = true;
      return answer;
    } catch (error) {
      // A script that begins with #!lua is refused before its first step, so nothing is half written.
      if (error instanceof ErrorReply && error.message.startsWith("OOM")) {
        console.error("[redis] it is full; nothing new can be written until something expires");
        throw new OperationError("CAPACITY_EXCEEDED", this.#refusals.full);
      }
      if (!isSilence(error)) throw error;
      this.#isAnswering = false;
      if (isChange && !wasNotSent(error)) {
        throw new OperationError("UNKNOWN_OUTCOME", "Połączenie urwało się w trakcie; zanim powtórzysz, sprawdź, czy rzecz się nie stała");
      }
      throw new OperationError(this.#refusals.silent.code, this.#refusals.silent.message);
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
