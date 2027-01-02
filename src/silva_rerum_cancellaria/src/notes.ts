/** Notes of the agents: inserted once and never touched again. Whoever changes their mind writes another note. */

import { RELATIONS, type Content, type Note, type Relation } from "shared-memory";
import type { Mongo } from "shared-mongo";
import { Book, fromStore } from "./book.ts";

export type NoteHead = Pick<Note, "id" | "at"> & { readonly content: Pick<Content, "domain" | "title" | Relation> };

export interface DomainCount {
  readonly domain: string;
  readonly notes: number;
  /** The highest number among them. */
  readonly last: number;
}

/** account: always the one that sealed the request. No method looks into the memory of two. */
export interface Notes {
  /** The number of the newest note, or 0. */
  last(account: string): Promise<number>;
  /** What lies under this message number now: this note, or an earlier one, which stays as it was. null when another note has taken its own number. */
  add(account: string, note: Note): Promise<Note | null>;
  find(account: string, id: number): Promise<Note | null>;
  /** Newest first, below the number `before`. */
  list(account: string, domain: string | undefined, before: number, limit: number): Promise<NoteHead[]>;
  /** Whole notes after this number, oldest first. */
  following(account: string, after: number, limit: number): Promise<Note[]>;
  /** The notes that say something about any of these, oldest first. */
  about(account: string, ids: readonly number[]): Promise<NoteHead[]>;
  count(account: string): Promise<DomainCount[]>;
}

const HEAD = { at: 1, "content.domain": 1, "content.title": 1, ...Object.fromEntries(RELATIONS.map((relation) => [`content.${relation}`, 1])) };
/** The numbers of all the notes that this one says something about, put beside it for the index. */
const ABOUT = "index.about";

export class MongoNotes implements Notes {
  readonly #mongo: Mongo;
  readonly #book: Book<Note>;

  constructor(mongo: Mongo) {
    this.#mongo = mongo;
    this.#book = new Book(mongo, "notes", { "content.domain": 1, _id: -1 }, { [ABOUT]: 1 });
  }

  last(account: string): Promise<number> {
    return this.#book.last(account);
  }

  add(account: string, note: Note): Promise<Note | null> {
    return this.#book.add(account, note, { about: RELATIONS.flatMap((relation) => note.content[relation]) });
  }

  find(account: string, id: number): Promise<Note | null> {
    return this.#mongo.ask(async () => {
      const note = await this.#book.of(account).findOne({ _id: { $eq: id } });
      return note === null ? null : fromStore(note);
    });
  }

  list(account: string, domain: string | undefined, before: number, limit: number): Promise<NoteHead[]> {
    const wanted = { _id: { $lt: before }, ...(domain === undefined ? {} : { "content.domain": { $eq: domain } }) };
    return this.#mongo.ask(async () => (await this.#book.of(account).find(wanted, { projection: HEAD }).sort({ _id: -1 }).limit(limit).toArray()).map(fromStore));
  }

  following(account: string, after: number, limit: number): Promise<Note[]> {
    return this.#mongo.ask(async () => (await this.#book.of(account).find({ _id: { $gt: after } }).sort({ _id: 1 }).limit(limit).toArray()).map(fromStore));
  }

  about(account: string, ids: readonly number[]): Promise<NoteHead[]> {
    return this.#mongo.ask(async () => (await this.#book.of(account).find({ [ABOUT]: { $in: [...ids] } }, { projection: HEAD }).sort({ _id: 1 }).toArray()).map(fromStore));
  }

  count(account: string): Promise<DomainCount[]> {
    const groups = [{ $group: { _id: "$content.domain", notes: { $sum: 1 }, last: { $max: "$_id" } } }];
    return this.#mongo.ask(async () => (await this.#book.of(account).aggregate(groups).toArray()).map(({ _id, notes, last }) => ({ domain: _id, notes, last })));
  }
}
