/** The registers: what is known of each memory without opening its notes. They can be made anew at any time from Silva Rerum. */

import type { Relation } from "shared-memory";
import type { Entry, GroupKind, Head, Posting } from "./entry.ts";

export interface Progress {
  /** The newest note that was entered or left out on purpose, and the number of its message; 0 and "" before the first one. */
  readonly last: number;
  readonly messageId: string;
  readonly notes: number;
  /** The sum of their lengths. */
  readonly length: number;
  /** Notes left out, because their signatures do not stand for them. */
  readonly skipped: number;
}

export interface Group {
  readonly key: string;
  /** As it was typed last. */
  readonly name: string;
  readonly notes: number;
}

export interface Later {
  readonly relation: Relation;
  readonly by: number;
}

export interface Filter {
  /** All of these at once. */
  readonly groups: readonly { readonly kind: GroupKind; readonly key: string }[];
  readonly since: number;
  readonly until: number;
}

/** account: always the one that sealed the request, or the author of the note. No method looks into the memory of two. */
export interface Registers {
  progress(account: string): Promise<Progress>;
  /** Whole or not at all. Does nothing when this note or a newer one has been there already. */
  enter(account: string, entry: Entry): Promise<void>;
  /** This note stays out, and the next one may come. */
  skip(account: string, id: number, messageId: string): Promise<void>;
  /** As if nothing had ever been entered. */
  forget(account: string): Promise<void>;
  /** Newest first. */
  ids(account: string, filter: Filter): Promise<number[]>;
  /** Those that somebody replaced or closed. */
  hidden(account: string): Promise<Set<number>>;
  /** In the order asked for, without those that are not there. */
  heads(account: string, ids: readonly number[]): Promise<(Head & { readonly later: readonly Later[] })[]>;
  /** For each word its notes. */
  postings(account: string, words: readonly string[]): Promise<Posting[][]>;
  groups(account: string, kind: GroupKind): Promise<Group[]>;
  /** The notes whose texts point to this one, newest first. */
  pointingTo(account: string, id: number): Promise<number[]>;
}
