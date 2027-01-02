import { MongoClient, type Collection, type IndexSpecification } from "mongodb";
import { DatabaseLine } from "./line.ts";

const ANSWER_WITHIN_MS = 3000;
const DUPLICATE_KEY = 11000;
/**
 * A change is confirmed only when it is in the journal on the disk. By default MongoDB
 * confirms up to 0.1 s earlier, and one that dies in that moment forgets what it has
 * confirmed: a revoked right would come back.
 */
const DURABLE = { w: 1, journal: true } as const;

/** The one connection of a service, which all its stores share. */
export class Mongo {
  readonly #client: MongoClient;
  readonly #line: DatabaseLine;
  readonly #indexes: (() => Promise<unknown>)[] = [];
  #indexing: Promise<unknown> | undefined;

  /** The address names the database as well. whenSilent: what the caller hears when it does not answer. */
  constructor(url: string, whenSilent: string) {
    this.#client = new MongoClient(url, { serverSelectionTimeoutMS: ANSWER_WITHIN_MS, writeConcern: DURABLE });
    this.#line = new DatabaseLine(() => this.#client.connect(), whenSilent);
  }

  /**
   * Ids are the services' own texts, not ObjectId; every store states what it returns.
   * indexes: in the order of the lists, so that a page is read from the index and nothing has to be sorted.
   */
  collection(name: string, ...indexes: IndexSpecification[]): Collection<any> {
    const collection = this.#client.db().collection<any>(name);
    this.#indexes.push(...indexes.map((index) => () => collection.createIndex(index)));
    return collection;
  }

  /** A collection of another database than the one in the address, for a store that gives every owner a database of its own. Its indexes are left to that store. */
  collectionIn(database: string, name: string): Collection<any> {
    return this.#client.db(database).collection<any>(name);
  }

  /** Whether the last question was answered. */
  get isAnswering(): boolean {
    return this.#line.isAnswering;
  }

  /** For reading, and for changes that may be repeated without harm. */
  ask<T>(question: () => Promise<T>): Promise<T> {
    return this.#line.ask(question);
  }

  /** For a change that would be made twice when repeated: if the line breaks, the caller hears that the outcome is unknown. */
  change<T>(question: () => Promise<T>): Promise<T> {
    return this.#line.change(question);
  }

  /** One small question, so that health tells the truth before anybody asks for anything. The first good one makes the indexes. */
  check(): Promise<void> {
    return this.ask(async () => {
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
  return (error as { code?: unknown }).code === DUPLICATE_KEY;
}

/** For a list with the newest first: everything that comes after `last`. field: the time by which it is sorted, and then by _id. */
export function olderThan(field: string, last: { readonly id: string; readonly at: number } | undefined): object {
  return last === undefined ? {} : { [field]: { $lte: last.at }, $or: [{ [field]: { $lt: last.at } }, { _id: { $lt: last.id } }] };
}
