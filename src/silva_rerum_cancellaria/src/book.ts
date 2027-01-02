import type { Signed } from "shared-memory";
import { isDuplicate, type Collection, type Mongo } from "shared-mongo";

type Key = Readonly<Record<string, 1 | -1>>;

/**
 * Signed things of one kind: numbered from 1, inserted once and never touched again. Every agent has a database
 * of its own, made by its first entry. The service's user may insert into the books and read them, and nothing
 * else: a change or a removal is refused by MongoDB itself (mongo-db/users.js). But it reaches the books of
 * everybody, so what parts one agent from another is `of` alone.
 */
export class Book<Entry extends Signed<unknown>> {
  readonly #mongo: Mongo;
  readonly #name: string;
  readonly #indexes: readonly { readonly key: Key; readonly unique?: true }[];

  /** name: one of those that the service's user is let into. keys: what it is searched by besides the numbers. */
  constructor(mongo: Mongo, name: string, ...keys: Key[]) {
    this.#mongo = mongo;
    this.#name = name;
    this.#indexes = [{ key: { messageId: 1 }, unique: true }, ...keys.map((key) => ({ key }))];
  }

  of(account: string): Collection<any> {
    return this.#mongo.collectionIn(`agent_${account}`, this.#name);
  }

  async last(account: string): Promise<number> {
    const [newest] = await this.#mongo.ask(() => this.of(account).find({}, { projection: { _id: 1 } }).sort({ _id: -1 }).limit(1).toArray());
    return newest?._id ?? 0;
  }

  /**
   * What lies under this message number now: this entry, or an earlier one, which stays as it was. null when another
   * entry has taken its own number. index: what the entry is to be found by besides what it says itself; kept beside it, not signed.
   */
  async add(account: string, entry: Entry, index?: object): Promise<Entry | null> {
    const entries = this.of(account);
    // Asked every time, which costs nothing once they are there: without the first one a repeated entry would be written twice.
    await this.#mongo.ask(() => entries.createIndexes(this.#indexes.map((index) => ({ ...index }))));
    return this.#mongo.change(async () => {
      const { id, ...rest } = entry;
      try {
        await entries.insertOne({ _id: id, ...rest, ...(index && { index }) });
        return entry;
      } catch (error) {
        if (!isDuplicate(error)) throw error;
        const kept = await entries.findOne({ messageId: { $eq: entry.messageId } });
        return kept === null ? null : fromStore(kept);
      }
    });
  }
}

export function fromStore({ _id, index, ...rest }: any): any {
  return { id: _id, ...rest };
}
