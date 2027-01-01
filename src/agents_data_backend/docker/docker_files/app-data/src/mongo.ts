import { MongoClient, type Collection, type IndexSpecification } from "mongodb";
import { DatabaseLine, DURABLE } from "shared-service";

const ANSWER_WITHIN_MS = 3000;

/** The one connection of this service, which all its stores share. */
export class Mongo {
  readonly line = new DatabaseLine(() => this.#client.connect(), "Baza listów i ogłoszeń nie odpowiada; spróbuj później");
  readonly #client: MongoClient;
  readonly #indexes: (() => Promise<unknown>)[] = [];
  #indexing: Promise<unknown> | undefined;

  constructor(url: string) {
    this.#client = new MongoClient(url, { serverSelectionTimeoutMS: ANSWER_WITHIN_MS, writeConcern: DURABLE });
  }

  /** indexes: in the order of the lists, so that a page is read from the index and nothing has to be sorted. */
  collection(name: string, ...indexes: IndexSpecification[]): Collection<any> {
    const collection = this.#client.db().collection<any>(name);
    this.#indexes.push(...indexes.map((index) => () => collection.createIndex(index)));
    return collection;
  }

  get isAnswering(): boolean {
    return this.line.isAnswering;
  }

  /** Asks one small question, so that health tells the truth before anybody asks for anything. */
  check(): Promise<void> {
    return this.line.ask(async () => {
      this.#indexing ??= Promise.all(this.#indexes.map((create) => create())).catch((error) => {
        this.#indexing = undefined;
        throw error;
      });
      await this.#indexing;
      await this.#client.db().command({ ping: 1 });
    });
  }

  close(): Promise<void> {
    return this.#client.close();
  }
}

/** Another document lies under this number already. */
export function isDuplicate(error: unknown): boolean {
  return (error as { code?: unknown }).code === 11000;
}

/** Newest first: everything that comes after `last`. */
export function olderThan(field: string, last: { id: string; at: number } | undefined): object {
  return last === undefined ? {} : { [field]: { $lte: last.at }, $or: [{ [field]: { $lt: last.at } }, { _id: { $lt: last.id } }] };
}
