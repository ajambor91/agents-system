import { OperationError } from "./errors.ts";

/** By name, so that services without a database need no driver. */
const SILENCE = new Set(["MongoServerSelectionError", "MongoNetworkError", "MongoNetworkTimeoutError", "MongoNotConnectedError", "MongoTopologyClosedError"]);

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

  async ask<T>(question: () => Promise<T>): Promise<T> {
    try {
      await this.#connect();
      const answer = await question();
      this.#isAnswering = true;
      return answer;
    } catch (error) {
      if (!(error instanceof Error && SILENCE.has(error.name))) throw error;
      this.#isAnswering = false;
      throw new OperationError("DATABASE_UNAVAILABLE", this.#whenSilent);
    }
  }
}
