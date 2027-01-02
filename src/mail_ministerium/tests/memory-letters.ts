import type { Letter, LetterHead, Letters, Side } from "../src/letters.ts";

/** The same contract as MongoLetters, for tests without a database. */
export class MemoryLetters implements Letters {
  readonly #letters: Letter[] = [];

  async send(letter: Letter): Promise<Letter> {
    const kept = this.#letters.find(({ id }) => id === letter.id);
    if (kept !== undefined) return kept;
    this.#letters.push(letter);
    return letter;
  }

  async list(side: Side, account: string, onlyUnseen: boolean, limit: number, last?: LetterHead): Promise<LetterHead[]> {
    return this.#letters
      .filter((letter) => letter[side] === account && (!onlyUnseen || letter.seenAt === null) && (last === undefined || newestFirst(last, letter) < 0))
      .sort(newestFirst)
      .slice(0, limit)
      .map(({ text, ...head }) => head);
  }

  async find(side: Side, account: string, id: string): Promise<Letter | null> {
    return this.#letters.find((letter) => letter.id === id && letter[side] === account) ?? null;
  }

  async markSeen(account: string, id: string, at: number): Promise<boolean> {
    const index = this.#letters.findIndex((letter) => letter.id === id && letter.to === account);
    if (index === -1) return false;
    const letter = this.#letters[index]!;
    this.#letters[index] = { ...letter, seenAt: letter.seenAt ?? at };
    return true;
  }
}

function newestFirst(one: LetterHead, other: LetterHead): number {
  return other.sentAt - one.sentAt || (one.id < other.id ? 1 : one.id > other.id ? -1 : 0);
}
