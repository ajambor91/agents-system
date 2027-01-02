import type { Note } from "shared-memory";
import type { DomainCount, NoteHead, Notes } from "../src/notes.ts";
import { MemoryBook } from "./memory-book.ts";

/** The same contract as MongoNotes, for tests without a database. */
export class MemoryNotes extends MemoryBook<Note> implements Notes {
  async find(account: string, id: number): Promise<Note | null> {
    return this.of(account).find((note) => note.id === id) ?? null;
  }

  async list(account: string, domain: string | undefined, before: number, limit: number): Promise<NoteHead[]> {
    return this.of(account)
      .filter(({ id, content }) => id < before && (domain === undefined || content.domain === domain))
      .sort((one, other) => other.id - one.id).slice(0, limit).map(headOf);
  }

  async following(account: string, after: number, limit: number): Promise<Note[]> {
    return this.of(account).filter(({ id }) => id > after).sort((one, other) => one.id - other.id).slice(0, limit);
  }

  async about(account: string, ids: readonly number[]): Promise<NoteHead[]> {
    return this.of(account)
      .filter(({ content: { corrects, replaces, disputes, closes } }) => [...corrects, ...replaces, ...disputes, ...closes].some((id) => ids.includes(id)))
      .sort((one, other) => one.id - other.id).map(headOf);
  }

  async count(account: string): Promise<DomainCount[]> {
    const counts = new Map<string, DomainCount>();
    for (const { id, content: { domain } } of this.of(account)) {
      const { notes, last } = counts.get(domain) ?? { notes: 0, last: 0 };
      counts.set(domain, { domain, notes: notes + 1, last: Math.max(last, id) });
    }
    return [...counts.values()];
  }
}

function headOf({ id, at, content: { text, people, topics, fields, ...content } }: Note): NoteHead {
  return { id, at, content };
}
