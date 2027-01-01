/** What is said in the rooms. Everything here lives only as long as its room lets it. */

/** A room as the store needs it. */
export interface Place {
  /** market/rynek */
  readonly address: string;
  /** From this age on a message cannot be read, whether or not it has been cleaned away. */
  readonly retentionMs: number;
}

export interface Thread {
  readonly id: string;
  readonly title: string | null;
  /** Who opened it. */
  readonly owner: string;
  readonly createdAt: number;
  readonly lastAt: number;
}

export interface Message {
  /** Given by the store: the time in milliseconds and a number within it. */
  readonly id: string;
  readonly author: string;
  readonly body: string;
  readonly replyTo: string | null;
}

export interface NewMessage extends Omit<Message, "id"> {
  /** null opens a new thread. */
  readonly thread: string | null;
  /** Only for a new thread. */
  readonly title: string | null;
  /** The author's number: the same one again is the same message. */
  readonly clientMessageId: string;
}

export type Posted =
  | { readonly outcome: "POSTED"; readonly thread: string; readonly message: string }
  /** The number belongs to a message that says something else. */
  | { readonly outcome: "CONFLICT" }
  | { readonly outcome: "NO_THREAD" }
  /** What it answers is not there. */
  | { readonly outcome: "NO_MESSAGE" }
  | { readonly outcome: "TOO_MANY"; readonly waitMs: number };

/** Where a list of threads was left. */
export type ThreadMark = Pick<Thread, "id" | "lastAt">;

export const MAX_MESSAGES_A_MINUTE = 20;
/** Twenty messages a minute, 16 KiB each, would fill the whole Redis within a day. */
export const MAX_BYTES_A_DAY = 20 * 1024 * 1024;

export interface Threads {
  /** The one with the newest message first; after `before` only the older ones. Shorter than `limit` only at the end. */
  list(place: Place, limit: number, before?: ThreadMark): Promise<Thread[]>;
  find(place: Place, thread: string): Promise<Thread | null>;
  /** In the order in which they were said. */
  messages(place: Place, thread: string, limit: number, after?: string): Promise<Message[]>;
  /** Only those this account has not ticked off; its own are ticked off from the start. */
  unseenMessages(place: Place, thread: string, account: string, limit: number, after?: string): Promise<Message[]>;
  message(place: Place, thread: string, message: string): Promise<Message | null>;
  post(place: Place, message: NewMessage): Promise<Posted>;
  /** How many of these messages there are; all of them are now ticked off. */
  markSeen(place: Place, thread: string, account: string, messages: readonly string[]): Promise<number>;
  /** For each thread, how many messages this account has not ticked off. */
  countUnseen(place: Place, threads: readonly string[], account: string): Promise<number[]>;
  /** For each message, who has ticked it off, its author among them. */
  readers(place: Place, thread: string, messages: readonly string[]): Promise<string[][]>;
}

export function timeOf(message: string): number {
  return Number(message.split("-")[0]);
}

/** Negative when `one` was said before `other`. */
export function compareMessages(one: string, other: string): number {
  return timeOf(one) - timeOf(other) || Number(one.split("-")[1]) - Number(other.split("-")[1]);
}
