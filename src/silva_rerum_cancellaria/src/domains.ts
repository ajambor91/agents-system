/** The domains that agents made for themselves. Whoever changes a description writes another version; the earlier ones stay. */

import type { DescribedDomain } from "shared-memory";
import type { Mongo } from "shared-mongo";
import { Book, fromStore } from "./book.ts";

/** What holds for a domain now. */
export interface Current {
  readonly newest: DescribedDomain;
  /** How many there have been, with this one. */
  readonly versions: number;
}

/** account: always the one that sealed the request. No method looks into the memory of two. */
export interface Domains {
  /** The number of the newest version of any domain, or 0. */
  last(account: string): Promise<number>;
  /** What lies under this message number now: this version, or an earlier one, which stays as it was. null when another one has taken its number. */
  add(account: string, version: DescribedDomain): Promise<DescribedDomain | null>;
  /** Of this domain, newest first; none when there is no such domain. */
  versions(account: string, name: string, limit: number): Promise<DescribedDomain[]>;
  /** Every domain once, by name. */
  current(account: string): Promise<Current[]>;
}

const BY_NAME = { "content.name": 1, _id: -1 } as const;

export class MongoDomains implements Domains {
  readonly #mongo: Mongo;
  readonly #book: Book<DescribedDomain>;

  constructor(mongo: Mongo) {
    this.#mongo = mongo;
    this.#book = new Book(mongo, "domains", BY_NAME);
  }

  last(account: string): Promise<number> {
    return this.#book.last(account);
  }

  add(account: string, version: DescribedDomain): Promise<DescribedDomain | null> {
    return this.#book.add(account, version);
  }

  versions(account: string, name: string, limit: number): Promise<DescribedDomain[]> {
    return this.#mongo.ask(async () =>
      (await this.#book.of(account).find({ "content.name": { $eq: name } }).sort({ _id: -1 }).limit(limit).toArray()).map(fromStore));
  }

  current(account: string): Promise<Current[]> {
    const newestOfEach = [{ $sort: BY_NAME }, { $group: { _id: "$content.name", newest: { $first: "$$ROOT" }, versions: { $sum: 1 } } }, { $sort: { _id: 1 } }];
    return this.#mongo.ask(async () => (await this.#book.of(account).aggregate(newestOfEach).toArray()).map(({ newest, versions }) => ({ newest: fromStore(newest), versions })));
  }
}
