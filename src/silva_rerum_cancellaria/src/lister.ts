/** Brings the notes to Metrica Regni: each right after it was written, and again whatever is missing there. */

import type { Note } from "shared-memory";
import type { Notes } from "./notes.ts";

export interface Progress {
  /** The newest note that the lists know of, or 0. */
  readonly last: number;
  readonly messageId: string;
}

/** The other side. Everything may be repeated, and throws when it was not done. */
export interface Lists {
  progress(account: string): Promise<Progress>;
  enter(account: string, notes: readonly Note[]): Promise<void>;
  forget(account: string): Promise<void>;
}

const BATCH_NOTES = 100;
/** One note more may pass this, so what is sent stays far below what the other side takes at once. */
const BATCH_SIGNS = 500_000;
/** The note is safe already, so its author waits only a moment to hear that it is in the lists as well. */
const PATIENCE_MS = 500;
/** After a failure nobody waits at all for so long. */
const PAUSE_MS = 5_000;

export class Lister {
  readonly #notes: Notes;
  readonly #lists: Lists;
  readonly #running = new Map<string, Promise<boolean>>();
  readonly #waiting = new Map<string, Promise<boolean>>();
  /** Accounts whose last attempt did not succeed, and when that was. */
  readonly #failures = new Map<string, number>();
  #isCatchingUp = false;

  constructor(notes: Notes, lists: Lists) {
    this.#notes = notes;
    this.#lists = lists;
  }

  /** Whether everything of this account that is written now is in the lists too. Never throws. */
  async list(account: string): Promise<boolean> {
    if (performance.now() - (this.#failures.get(account) ?? -Infinity) < PAUSE_MS) return false;
    let timer: NodeJS.Timeout | undefined;
    const impatience = new Promise<boolean>((resolve) => void (timer = setTimeout(resolve, PATIENCE_MS, false)));
    try {
      return await Promise.race([this.#bring(account), impatience]);
    } finally {
      clearTimeout(timer);
    }
  }

  /**
   * After a restart of either side, or a restored backup. Never throws, and does nothing while the last time still goes on.
   * accounts: read from the files of the office, which may be just being replaced.
   */
  async catchUp(accounts: () => readonly string[]): Promise<void> {
    if (this.#isCatchingUp) return;
    this.#isCatchingUp = true;
    try {
      // One after another: nobody is waiting, and the agents' own requests should not have to.
      for (const account of accounts()) await this.#bring(account);
    } catch (error) {
      console.error(`[lists] the accounts cannot be read now: ${(error as Error).message}`);
    } finally {
      this.#isCatchingUp = false;
    }
  }

  /** One at a time for an account. Whoever comes while one is under way needs the next one, and shares it with the others. */
  #bring(account: string): Promise<boolean> {
    const waiting = this.#waiting.get(account);
    if (waiting !== undefined) return waiting;
    const next = (async () => {
      await this.#running.get(account);
      this.#waiting.delete(account);
      const now = this.#bringMissing(account);
      this.#running.set(account, now);
      return now;
    })();
    this.#waiting.set(account, next);
    return next;
  }

  async #bringMissing(account: string): Promise<boolean> {
    try {
      const progress = await this.#lists.progress(account);
      let { last } = progress;
      // Another note under the same number, or none: an older memory was restored, and the lists tell of one that is gone.
      if (last > 0 && (await this.#notes.find(account, last))?.messageId !== progress.messageId) {
        await this.#lists.forget(account);
        last = 0;
      }
      for (;;) {
        const batch = await this.#notes.following(account, last, BATCH_NOTES);
        if (batch.length === 0) break;
        let signs = 0;
        const sent = batch.filter(({ content }, index) => index === 0 || (signs += content.text.length) < BATCH_SIGNS);
        await this.#lists.enter(account, sent);
        last = sent.at(-1)!.id;
      }
      if (this.#failures.delete(account)) console.warn(`[lists] they have all notes of ${account} again`);
      return true;
    } catch (error) {
      if (!this.#failures.has(account)) console.error(`[lists] notes of ${account} are safe, but the lists do not know of all of them yet: ${(error as Error).message}`);
      this.#failures.set(account, performance.now());
      return false;
    }
  }
}
