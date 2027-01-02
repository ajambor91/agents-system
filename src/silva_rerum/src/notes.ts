/** Notes of the agents: inserted once and never touched again. Whoever changes their mind writes another note. */

import { isDuplicate, type Collection, type Mongo } from "shared-mongo";

/** What a note may say about earlier ones, by their numbers. */
export const RELATIONS = ["corrects", "replaces", "disputes", "closes"] as const;
export type Relation = (typeof RELATIONS)[number];
export type Relations = { readonly [relation in Relation]: readonly number[] };

/** What the agent signed: JSON.stringify of these fields in this order. Therefore they are kept as they came, in one piece. */
export interface Content extends Relations {
  readonly domain: string;
  readonly title: string;
  readonly text: string;
}

export interface Note {
  /** The number in the memory of this agent: from 1, with no gaps. A missing one means that somebody took a note away. */
  readonly id: number;
  readonly messageId: string;
  readonly at: number;
  readonly content: Content;
  readonly seal: { readonly kid: string; readonly payload: string; readonly signature: string };
}

export type NoteHead = Pick<Note, "id" | "at"> & { readonly content: Omit<Content, "text"> };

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
  /** The notes that say something about any of these, oldest first. */
  about(account: string, ids: readonly number[]): Promise<NoteHead[]>;
  count(account: string): Promise<DomainCount[]>;
}

const INDEXES = [{ key: { messageId: 1 }, unique: true }, { key: { "content.domain": 1, _id: -1 } }, { key: { about: 1 } }] as const;
const HEAD = { at: 1, "content.domain": 1, "content.title": 1, ...Object.fromEntries(RELATIONS.map((relation) => [`content.${relation}`, 1])) };

/**
 * Every agent has a database of its own, made by its first note. The service's user may insert into them and read them,
 * and nothing else: a change or a removal is refused by MongoDB itself (mongo-db/users.js). But it reaches all of them,
 * so what parts one agent from another is #of alone.
 */
export class MongoNotes implements Notes {
  readonly #mongo: Mongo;

  constructor(mongo: Mongo) {
    this.#mongo = mongo;
  }

  async last(account: string): Promise<number> {
    const [newest] = await this.#mongo.ask(() => this.#of(account).find({}, { projection: { _id: 1 } }).sort({ _id: -1 }).limit(1).toArray());
    return newest?._id ?? 0;
  }

  async add(account: string, note: Note): Promise<Note | null> {
    const notes = this.#of(account);
    // Asked every time, which costs nothing once they are there: without the first one a repeated note would be written twice.
    await this.#mongo.ask(() => notes.createIndexes(INDEXES.map((index) => ({ ...index }))));
    return this.#mongo.change(async () => {
      const { id, ...rest } = note;
      try {
        await notes.insertOne({ _id: id, ...rest, about: RELATIONS.flatMap((relation) => note.content[relation]) });
        return note;
      } catch (error) {
        if (!isDuplicate(error)) throw error;
        const kept = await notes.findOne({ messageId: { $eq: note.messageId } });
        return kept === null ? null : fromStore(kept);
      }
    });
  }

  find(account: string, id: number): Promise<Note | null> {
    return this.#mongo.ask(async () => {
      const note = await this.#of(account).findOne({ _id: { $eq: id } });
      return note === null ? null : fromStore(note);
    });
  }

  list(account: string, domain: string | undefined, before: number, limit: number): Promise<NoteHead[]> {
    const wanted = { _id: { $lt: before }, ...(domain === undefined ? {} : { "content.domain": { $eq: domain } }) };
    return this.#mongo.ask(async () => (await this.#of(account).find(wanted, { projection: HEAD }).sort({ _id: -1 }).limit(limit).toArray()).map(fromStore));
  }

  about(account: string, ids: readonly number[]): Promise<NoteHead[]> {
    return this.#mongo.ask(async () => (await this.#of(account).find({ about: { $in: [...ids] } }, { projection: HEAD }).sort({ _id: 1 }).toArray()).map(fromStore));
  }

  count(account: string): Promise<DomainCount[]> {
    const groups = [{ $group: { _id: "$content.domain", notes: { $sum: 1 }, last: { $max: "$_id" } } }];
    return this.#mongo.ask(async () => (await this.#of(account).aggregate(groups).toArray()).map(({ _id, notes, last }) => ({ domain: _id, notes, last })));
  }

  #of(account: string): Collection<any> {
    return this.#mongo.collectionIn(`agent_${account}`, "notes");
  }
}

function fromStore({ _id, about, ...rest }: any): any {
  return { id: _id, ...rest };
}
