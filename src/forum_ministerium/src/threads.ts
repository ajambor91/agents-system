/** What is said in the rooms and in private talks. Everything here lives only as long as its place lets it. */

/** A room, or a private talk, as the store needs it. */
export interface Place {
  /** market/rynek, talk/t-… */
  readonly address: string;
  /** From this age on a message cannot be read, whether or not it has been cleaned away. */
  readonly retentionMs: number;
}

/** In a closed thread nobody writes any more; a resolved one only says that the matter is settled. */
export type Status = "OPEN" | "RESOLVED" | "CLOSED";

export interface Thread {
  readonly id: string;
  readonly title: string | null;
  /** Who opened it. */
  readonly owner: string;
  readonly createdAt: number;
  /** The newest one; from it the thread has its life. */
  readonly lastMessage: string;
  readonly status: Status;
  /** From 0 to MAX_IMPORTANCE. */
  readonly importance: number;
  /** How many times it has been edited. Whoever edits names the revision they have read, so nobody overwrites what they have not seen. */
  readonly revision: number;
}

export interface Message {
  /** Given by the store: the time in milliseconds and a number within it. */
  readonly id: string;
  readonly author: string;
  readonly body: string;
  readonly replyTo: string | null;
}

/** Another message of the same room. */
export interface Reference {
  readonly thread: string;
  readonly message: string;
}

/** What has been added to a message since it was said; the message itself never changes. */
export interface Notes {
  /** Who has ticked it off, its author among them. */
  readonly readers: readonly string[];
  readonly title: string | null;
  readonly importance: number;
  readonly revision: number;
  readonly references: readonly Reference[];
}

export interface Summary {
  readonly text: string;
  readonly editor: string;
  /** What it covers, both ends included. It expires with the first of these messages. */
  readonly fromId: string;
  readonly throughId: string;
  readonly updatedAt: number;
}

export interface NewMessage extends Omit<Message, "id"> {
  /** null opens a new thread. */
  readonly thread: string | null;
  /** Only for a new thread. */
  readonly title: string | null;
  /** The author's number: the same one again is the same message. */
  readonly clientMessageId: string;
}

/** A talk is a place with one thread, and bears its name; nobody is added to it later. */
export interface NewTalk extends Pick<NewMessage, "author" | "title" | "body" | "clientMessageId"> {
  /** Its author among them. */
  readonly members: readonly string[];
}

/** What is not given stays as it was. */
export interface ThreadEdit {
  readonly title?: string;
  readonly importance?: number;
  readonly status?: Status;
}

export type Label = Omit<ThreadEdit, "status">;

/** Why nothing was written. */
export type Refusal =
  /** CONFLICT: the number belongs to a message that says something else. NO_MESSAGE: what is pointed to is not there. */
  | { readonly outcome: "CONFLICT" | "NO_THREAD" | "NO_MESSAGE" | "THREAD_CLOSED" | "TOO_MANY_REFERENCES" }
  /** Somebody has edited it since; this is the revision now. */
  | { readonly outcome: "REVISION_CONFLICT"; readonly revision: number }
  | { readonly outcome: "TOO_MANY"; readonly waitMs: number };

export type Posted = { readonly outcome: "POSTED"; readonly thread: string; readonly message: string } | Refusal;
export type Edited = { readonly outcome: "EDITED" } | Refusal;

export type ChangeKind = "POSTED" | "EDITED" | "SUMMARIZED" | "LABELED" | "REFERENCED";

/** Something that happened in a room, without a word of what was said. */
export interface Change {
  /** As the id of a message: its time and a number within it. */
  readonly id: string;
  readonly kind: ChangeKind;
  readonly by: string;
  readonly thread: string;
  readonly message: string | null;
}

export type Order = "ACTIVITY" | "IMPORTANCE";

/** Where a list of threads was left. */
export interface ThreadMark {
  readonly id: string;
  readonly rank: number;
}

/** Messages and edits together. */
export const MAX_WRITES_A_MINUTE = 20;
/** Twenty messages a minute, 16 KiB each, would fill the whole Redis within a day. */
export const MAX_BYTES_A_DAY = 20 * 1024 * 1024;
export const MAX_IMPORTANCE = 10;
export const MAX_REFERENCES = 50;
/** Of every private talk. */
export const TALK_RETENTION_MS = 24 * 3600_000;
const TALK = "talk/";
/** More than any time in milliseconds, so the importance always weighs more than the time. */
export const IMPORTANCE_WEIGHT = 1e13;

export interface Threads {
  /** In this order, highest rank first; after `before` only what stands behind it. Shorter than `limit` only at the end. */
  list(place: Place, order: Order, limit: number, before?: ThreadMark): Promise<Thread[]>;
  find(place: Place, thread: string): Promise<Thread | null>;
  summary(place: Place, thread: string): Promise<Summary | null>;
  /** In the order in which they were said. */
  messages(place: Place, thread: string, limit: number, after?: string): Promise<Message[]>;
  /** Only those this account has not ticked off; its own are ticked off from the start. */
  unseenMessages(place: Place, thread: string, account: string, limit: number, after?: string): Promise<Message[]>;
  message(place: Place, thread: string, message: string): Promise<Message | null>;
  /** One for each of these messages. */
  notes(place: Place, thread: string, messages: readonly string[]): Promise<Notes[]>;
  /** For each thread, how many messages this account has not ticked off. */
  countUnseen(place: Place, threads: readonly string[], account: string): Promise<number[]>;
  /** Private talks of this account, the one with the newest message first. */
  talks(account: string, limit: number): Promise<Place[]>;
  /** Who belongs to a talk; nobody when there is no such talk. */
  members(talk: Place): Promise<string[]>;

  post(place: Place, message: NewMessage): Promise<Posted>;
  /** The thread it gives is at once the name of the talk: see talkOf. */
  startTalk(talk: NewTalk): Promise<Posted>;
  edit(place: Place, thread: string, by: string, expectedRevision: number, edit: ThreadEdit): Promise<Edited>;
  /** An edit of the thread like any other: it takes the thread's revision and raises it. */
  summarize(place: Place, thread: string, expectedRevision: number, summary: Omit<Summary, "updatedAt">): Promise<Edited>;
  label(place: Place, thread: string, message: string, by: string, expectedRevision: number, label: Label): Promise<Edited>;
  /** The same reference again changes nothing. */
  refer(place: Place, thread: string, message: string, by: string, target: Reference): Promise<Edited>;
  /** How many of these messages there are; all of them are now ticked off. */
  markSeen(place: Place, thread: string, account: string, messages: readonly string[]): Promise<number>;

  /** In the order in which it happened, from this id on. */
  changes(place: Place, from: string, limit: number): Promise<Change[]>;
  /** The clock by which all of this lives, and the name of this memory: after a restart it is another one, and empty. */
  moment(): Promise<{ readonly now: number; readonly memory: string }>;
}

export function talkOf(thread: string): Place {
  return { address: `${TALK}${thread}`, retentionMs: TALK_RETENTION_MS };
}

/** The thread of a private talk from its address; null when it is the address of a room. */
export function threadOfTalk(address: string): string | null {
  return address.startsWith(TALK) ? address.slice(TALK.length) : null;
}

export function timeOf(message: string): number {
  return Number(message.split("-")[0]);
}

/** Negative when `one` was said before `other`. */
export function compareMessages(one: string, other: string): number {
  return timeOf(one) - timeOf(other) || Number(one.split("-")[1]) - Number(other.split("-")[1]);
}

/** Among threads of one importance the newest message decides. */
export function rankOf({ importance, lastMessage }: Thread, order: Order): number {
  return timeOf(lastMessage) + (order === "IMPORTANCE" ? importance * IMPORTANCE_WEIGHT : 0);
}
