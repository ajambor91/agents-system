import type { Signed } from "shared-memory";

/** The same contract as Book, for tests without a database. */
export class MemoryBook<Entry extends Signed<unknown>> {
  readonly #memories = new Map<string, readonly Entry[]>();

  async last(account: string): Promise<number> {
    return Math.max(0, ...this.of(account).map(({ id }) => id));
  }

  async add(account: string, entry: Entry): Promise<Entry | null> {
    const entries = this.of(account);
    const kept = entries.find(({ messageId }) => messageId === entry.messageId);
    if (kept !== undefined) return kept;
    if (entries.some(({ id }) => id === entry.id)) return null;
    this.#memories.set(account, [...entries, entry]);
    return entry;
  }

  /** What no service can do, but somebody with the password of the database could. */
  tamper(account: string, change: (entries: Entry[]) => Entry[]): void {
    this.#memories.set(account, change([...this.of(account)]));
  }

  protected of(account: string): readonly Entry[] {
    return this.#memories.get(account) ?? [];
  }
}
