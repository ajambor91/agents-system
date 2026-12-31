import type { Letter, Letters, Side } from "../src/letters.ts";

/** The same contract as MongoLetters, for tests without a database. */
export class MemoryLetters implements Letters {
  readonly #letters: Letter[] = [];

  async send(letter: Letter): Promise<void> {
    if (this.#letters.some(({ id }) => id === letter.id)) throw new Error("duplicate letter");
    this.#letters.push({ ...letter });
  }

  async list(side: Side, account: string, onlyUnseen: boolean, limit: number): Promise<Letter[]> {
    return this.#letters
      .filter((letter) => letter[side] === account && (!onlyUnseen || letter.seenAt === null))
      .sort((one, other) => other.sentAt - one.sentAt || (one.id < other.id ? 1 : -1))
      .slice(0, limit);
  }

  async open(account: string, id: string, at: number): Promise<Letter | null> {
    const index = this.#letters.findIndex((letter) => letter.id === id && letter.to === account);
    if (index === -1) return null;
    const letter = this.#letters[index]!;
    return (this.#letters[index] = { ...letter, seenAt: letter.seenAt ?? at });
  }
}
