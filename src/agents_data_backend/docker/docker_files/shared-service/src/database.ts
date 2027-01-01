import { OperationError } from "./errors.ts";

// By name, so that services without a database need no driver.
/** The question never left, so nothing has happened. */
const NOT_SENT = new Set(["MongoServerSelectionError", "MongoNotConnectedError", "MongoTopologyClosedError", "MongoPoolClearedError"]);
/** The line broke; the database may have done what it was asked. */
const BROKEN = new Set(["MongoNetworkError", "MongoNetworkTimeoutError", "PoolClearedOnNetworkError"]);

/**
 * For every MongoClient: a change is confirmed only when it is in the journal on the
 * disk. By default MongoDB confirms up to 0.1 s earlier, and one that dies in that
 * moment forgets what it has confirmed: a revoked right would come back.
 */
export const DURABLE = { w: 1, journal: true } as const;

/** Questions to the database; when it is silent the caller gets DATABASE_UNAVAILABLE instead of a fault. */
export class DatabaseLine {
  readonly #connect: () => Promise<unknown>;
  readonly #whenSilent: string;
  #isAnswering = false;

  /**
   * connect: MongoClient.connect, which does nothing on an open connection. Asked
   * before every question: a client whose first connection failed stays closed
   * for good and does not try again by itself.
   */
  constructor(connect: () => Promise<unknown>, whenSilent: string) {
    this.#connect = connect;
    this.#whenSilent = whenSilent;
  }

  /** Whether the last question was answered. */
  get isAnswering(): boolean {
    return this.#isAnswering;
  }

  /** For reading, and for changes that may be repeated without harm. */
  ask<T>(question: () => Promise<T>): Promise<T> {
    return this.#send(question, "DATABASE_UNAVAILABLE");
  }

  /** For a change that would be made twice when repeated: if the line breaks, the caller hears that the outcome is unknown. */
  change<T>(question: () => Promise<T>): Promise<T> {
    return this.#send(question, "UNKNOWN_OUTCOME");
  }

  async #send<T>(question: () => Promise<T>, whenBroken: string): Promise<T> {
    try {
      await this.#connect();
      const answer = await question();
      this.#isAnswering = true;
      return answer;
    } catch (error) {
      const name = error instanceof Error ? error.name : "";
      if (!NOT_SENT.has(name) && !BROKEN.has(name)) throw error;
      this.#isAnswering = false;
      if (BROKEN.has(name) && whenBroken === "UNKNOWN_OUTCOME") {
        throw new OperationError("UNKNOWN_OUTCOME", "Połączenie z bazą urwało się w trakcie; zanim powtórzysz, sprawdź, czy rzecz się nie stała");
      }
      throw new OperationError("DATABASE_UNAVAILABLE", this.#whenSilent);
    }
  }
}
