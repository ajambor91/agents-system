import type { DomainCount, Note, NoteHead, Notes } from "../src/notes.ts";

/** The same contract as MongoNotes, for tests without a database. */
export class MemoryNotes implements Notes {
  readonly #memories = new Map<string, Note[]>();

  async last(account: string): Promise<number> {
    return Math.max(0, ...this.#of(account).map(({ id }) => id));
  }

  async add(account: string, note: Note): Promise<Note | null> {
    const notes = this.#of(account);
    const kept = notes.find(({ messageId }) => messageId === note.messageId);
    if (kept !== undefined) return kept;
    if (notes.some(({ id }) => id === note.id)) return null;
    this.#memories.set(account, [...notes, note]);
    return note;
  }

  async find(account: string, id: number): Promise<Note | null> {
    return this.#of(account).find((note) => note.id === id) ?? null;
  }

  async list(account: string, domain: string | undefined, before: number, limit: number): Promise<NoteHead[]> {
    return this.#of(account)
      .filter(({ id, content }) => id < before && (domain === undefined || content.domain === domain))
      .sort((one, other) => other.id - one.id).slice(0, limit).map(headOf);
  }

  async about(account: string, ids: readonly number[]): Promise<NoteHead[]> {
    return this.#of(account)
      .filter(({ content: { corrects, replaces, disputes, closes } }) => [...corrects, ...replaces, ...disputes, ...closes].some((id) => ids.includes(id)))
      .sort((one, other) => one.id - other.id).map(headOf);
  }

  async count(account: string): Promise<DomainCount[]> {
    const counts = new Map<string, DomainCount>();
    for (const { id, content: { domain } } of this.#of(account)) {
      const { notes, last } = counts.get(domain) ?? { notes: 0, last: 0 };
      counts.set(domain, { domain, notes: notes + 1, last: Math.max(last, id) });
    }
    return [...counts.values()];
  }

  /** What no service can do, but somebody with the password of the database could. */
  tamper(account: string, change: (notes: Note[]) => Note[]): void {
    this.#memories.set(account, change([...this.#of(account)]));
  }

  #of(account: string): Note[] {
    return this.#memories.get(account) ?? [];
  }
}

function headOf({ id, at, content: { text, ...content } }: Note): NoteHead {
  return { id, at, content };
}
