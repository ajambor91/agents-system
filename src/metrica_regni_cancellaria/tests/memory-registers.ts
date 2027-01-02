import type { Entry, GroupKind, Head, Posting } from "../src/entry.ts";
import type { Filter, Group, Later, Progress, Registers } from "../src/registers.ts";

interface Lists {
  progress: Progress;
  entries: Entry[];
}

/** The same contract as RedisRegisters, for tests without Redis. */
export class MemoryRegisters implements Registers {
  readonly #lists = new Map<string, Lists>();

  async progress(account: string): Promise<Progress> {
    return this.#of(account).progress;
  }

  async enter(account: string, entry: Entry): Promise<void> {
    const { progress, entries } = this.#of(account);
    if (entry.head.id <= progress.last) return;
    const length = entry.words.values().next().value?.length ?? 0;
    this.#lists.set(account, {
      progress: { ...progress, last: entry.head.id, messageId: entry.messageId, notes: progress.notes + 1, length: progress.length + length }, entries: [...entries, entry],
    });
  }

  async skip(account: string, id: number, messageId: string): Promise<void> {
    const { progress, entries } = this.#of(account);
    if (id > progress.last) this.#lists.set(account, { progress: { ...progress, last: id, messageId, skipped: progress.skipped + 1 }, entries });
  }

  async forget(account: string): Promise<void> {
    this.#lists.delete(account);
  }

  async ids(account: string, { groups, since, until }: Filter): Promise<number[]> {
    return this.#newest(account, ({ head, groups: own }) => head.at >= since && head.at <= until
      && groups.every(({ kind, key }) => own.some((group) => group.kind === kind && group.key === key)));
  }

  async hidden(account: string): Promise<Set<number>> {
    return new Set(this.#of(account).entries.flatMap(({ hides }) => hides));
  }

  async heads(account: string, ids: readonly number[]): Promise<(Head & { later: Later[] })[]> {
    const { entries } = this.#of(account);
    return ids.flatMap((id) => entries.filter(({ head }) => head.id === id)).map(({ head }) => ({
      ...head, later: entries.flatMap((entry) => entry.about.filter((one) => one.id === head.id).map(({ relation }) => ({ relation, by: entry.head.id }))),
    }));
  }

  async postings(account: string, words: readonly string[]): Promise<Posting[][]> {
    return words.map((word) => this.#of(account).entries.flatMap(({ head, words: own }) => own.has(word) ? [{ id: head.id, ...own.get(word)! }] : []));
  }

  async groups(account: string, kind: GroupKind): Promise<Group[]> {
    const names = new Map<string, Group>();
    for (const { key, shown } of this.#of(account).entries.flatMap(({ groups }) => groups.filter((group) => group.kind === kind))) {
      names.set(key, { key, name: shown, notes: (names.get(key)?.notes ?? 0) + 1 });
    }
    return [...names.values()];
  }

  async pointingTo(account: string, id: number): Promise<number[]> {
    return this.#newest(account, ({ head }) => head.links.notes.includes(id));
  }

  #newest(account: string, isWanted: (entry: Entry) => boolean): number[] {
    return this.#of(account).entries.filter(isWanted).map(({ head }) => head.id).sort((one, other) => other - one);
  }

  #of(account: string): Lists {
    return this.#lists.get(account) ?? { progress: { last: 0, messageId: "", notes: 0, length: 0, skipped: 0 }, entries: [] };
  }
}
