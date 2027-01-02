import { randomUUID } from "node:crypto";
import {
  compareMessages, MAX_BYTES_A_DAY, MAX_REFERENCES, MAX_WRITES_A_MINUTE, rankOf, talkOf, timeOf, type Change, type ChangeKind, type Edited, type Label, type Message,
  type NewMessage, type NewTalk, type Notes, type Order, type Place, type Posted, type Reference, type Refusal, type Summary, type Thread, type ThreadEdit,
  type ThreadMark, type Threads,
} from "../src/threads.ts";

interface Kept {
  thread: Thread;
  summary: Summary | null;
  readonly messages: Message[];
  readonly seen: Map<string, Set<string>>;
  readonly notes: Map<string, Omit<Notes, "readers">>;
}

interface KeptPlace {
  /** Empty in a room. */
  readonly members: string[];
  readonly threads: Map<string, Kept>;
  readonly changes: Change[];
}

const UNTOUCHED = { title: null, importance: 0, revision: 0, references: [] };

/** The same contract as RedisThreads, for tests without Redis. Nothing is cleaned away here, only hidden. */
export class MemoryThreads implements Threads {
  readonly #places = new Map<string, KeptPlace>();
  readonly #sent = new Map<string, { content: string; thread: string; message: string }>();
  readonly #written = new Map<string, { at: number; bytes: number }[]>();
  readonly #clock: () => number;
  #memory = randomUUID();
  #count = 0;

  constructor(clock: () => number = Date.now) {
    this.#clock = clock;
  }

  /** As when Redis is restarted. */
  forget(): void {
    for (const kept of [this.#places, this.#sent, this.#written]) kept.clear();
    this.#memory = randomUUID();
  }

  async list(place: Place, order: Order, limit: number, before?: ThreadMark): Promise<Thread[]> {
    return [...this.#place(place).threads.values()].map(({ thread }) => thread)
      .filter((thread) => this.#lives(place, thread.lastMessage))
      .map((thread) => ({ thread, id: thread.id, rank: rankOf(thread, order) }))
      .filter((one) => before === undefined || highestFirst(before, one) < 0)
      .sort(highestFirst).slice(0, limit).map(({ thread }) => thread);
  }

  async find(place: Place, thread: string): Promise<Thread | null> {
    const kept = this.#place(place).threads.get(thread);
    return kept !== undefined && this.#lives(place, kept.thread.lastMessage) ? kept.thread : null;
  }

  async summary(place: Place, thread: string): Promise<Summary | null> {
    const summary = this.#place(place).threads.get(thread)?.summary ?? null;
    return summary !== null && this.#lives(place, summary.fromId) ? summary : null;
  }

  async messages(place: Place, thread: string, limit: number, after?: string): Promise<Message[]> {
    return (this.#place(place).threads.get(thread)?.messages ?? [])
      .filter(({ id }) => this.#lives(place, id) && (after === undefined || compareMessages(id, after) > 0)).slice(0, limit);
  }

  async unseenMessages(place: Place, thread: string, account: string, limit: number, after?: string): Promise<Message[]> {
    const seen = this.#place(place).threads.get(thread)?.seen.get(account);
    return (await this.messages(place, thread, Infinity, after)).filter(({ id }) => !seen?.has(id)).slice(0, limit);
  }

  async message(place: Place, thread: string, message: string): Promise<Message | null> {
    return (await this.messages(place, thread, Infinity)).find(({ id }) => id === message) ?? null;
  }

  async notes(place: Place, thread: string, messages: readonly string[]): Promise<Notes[]> {
    const { notes, seen } = this.#place(place).threads.get(thread) ?? { notes: new Map(), seen: new Map() };
    return messages.map((id) => {
      const { references, ...note } = notes.get(id) ?? UNTOUCHED;
      return {
        ...note, readers: [...seen].filter(([, ids]) => ids.has(id)).map(([account]) => account).sort(),
        references: references.filter(({ message }: Reference) => this.#lives(place, message)).sort((one: Reference, other: Reference) => compareMessages(one.message, other.message)),
      };
    });
  }

  async countUnseen(place: Place, threads: readonly string[], account: string): Promise<number[]> {
    return Promise.all(threads.map(async (thread) => (await this.unseenMessages(place, thread, account, Infinity)).length));
  }

  async talks(account: string, limit: number): Promise<Place[]> {
    const talks = [...this.#places.values()].filter(({ members }) => members.includes(account)).flatMap(({ threads }) => [...threads.values()].map(({ thread }) => thread));
    return talks.filter(({ id, lastMessage }) => this.#lives(talkOf(id), lastMessage))
      .sort((one, other) => compareMessages(other.lastMessage, one.lastMessage)).slice(0, limit).map(({ id }) => talkOf(id));
  }

  async members(talk: Place): Promise<string[]> {
    const { members, threads } = this.#place(talk);
    return [...threads.values()].some(({ thread }) => this.#lives(talk, thread.lastMessage)) ? [...members].sort() : [];
  }

  async post(place: Place, message: NewMessage): Promise<Posted> {
    return this.#post(place, newThread(), message, place.address);
  }

  async startTalk({ members, ...message }: NewTalk): Promise<Posted> {
    const thread = newThread();
    return this.#post(talkOf(thread), thread, { ...message, thread: null, replyTo: null }, "talk", [...members].sort());
  }

  async #post(place: Place, newThread: string, { clientMessageId, ...message }: NewMessage, numbers: string, members: readonly string[] = []): Promise<Posted> {
    const { author, title, body, replyTo } = message;
    const number = `${numbers} ${author} ${clientMessageId}`;
    const content = JSON.stringify([message, members]);
    const sent = this.#sent.get(number);
    if (sent !== undefined && this.#lives(place, sent.message)) {
      return sent.content === content ? { outcome: "POSTED", thread: sent.thread, message: sent.message } : { outcome: "CONFLICT" };
    }
    const standing = message.thread === null ? null : await this.find(place, message.thread);
    if (message.thread !== null && standing === null) return { outcome: "NO_THREAD" };
    if (standing?.status === "CLOSED") return { outcome: "THREAD_CLOSED" };
    if (replyTo !== null && await this.message(place, message.thread!, replyTo) === null) return { outcome: "NO_MESSAGE" };
    const refusal = this.#write(author, (title ?? "") + body);
    if (refusal !== null) return refusal;

    const id = this.#nextId();
    const thread = message.thread ?? newThread;
    this.#place(place).members.push(...members);
    const kept: Kept = this.#place(place).threads.get(thread) ?? {
      thread: { id: thread, title, owner: author, createdAt: timeOf(id), lastMessage: id, status: "OPEN", importance: 0, revision: 0 },
      summary: null, messages: [], seen: new Map(), notes: new Map(),
    };
    this.#place(place).threads.set(thread, kept);
    kept.thread = { ...kept.thread, lastMessage: id };
    kept.messages.push({ id, author, body, replyTo });
    kept.seen.set(author, (kept.seen.get(author) ?? new Set()).add(id));
    this.#sent.set(number, { content, thread, message: id });
    this.#tell(place, "POSTED", author, thread, id);
    return { outcome: "POSTED", thread, message: id };
  }

  async edit(place: Place, thread: string, by: string, expectedRevision: number, edit: ThreadEdit): Promise<Edited> {
    const kept = this.#editable(place, thread, expectedRevision);
    if ("outcome" in kept) return kept;
    const refusal = this.#write(by, edit.title);
    if (refusal !== null) return refusal;
    kept.thread = { ...kept.thread, ...edit, title: (edit.title ?? kept.thread.title) || null, revision: expectedRevision + 1 };
    this.#tell(place, "EDITED", by, thread, null);
    return { outcome: "EDITED" };
  }

  async summarize(place: Place, thread: string, expectedRevision: number, summary: Omit<Summary, "updatedAt">): Promise<Edited> {
    const covered = await Promise.all([summary.fromId, summary.throughId].map((id) => this.message(place, thread, id)));
    const kept = this.#editable(place, thread, expectedRevision);
    if ("outcome" in kept) return kept;
    if (covered.includes(null)) return { outcome: "NO_MESSAGE" };
    const refusal = this.#write(summary.editor, summary.text);
    if (refusal !== null) return refusal;
    kept.summary = { ...summary, updatedAt: this.#clock() };
    kept.thread = { ...kept.thread, revision: expectedRevision + 1 };
    this.#tell(place, "SUMMARIZED", summary.editor, thread, null);
    return { outcome: "EDITED" };
  }

  async label(place: Place, thread: string, message: string, by: string, expectedRevision: number, label: Label): Promise<Edited> {
    if (await this.message(place, thread, message) === null) return { outcome: "NO_MESSAGE" };
    const { notes } = this.#place(place).threads.get(thread)!;
    const note = notes.get(message) ?? UNTOUCHED;
    if (note.revision !== expectedRevision) return { outcome: "REVISION_CONFLICT", revision: note.revision };
    const refusal = this.#write(by, label.title);
    if (refusal !== null) return refusal;
    notes.set(message, { ...note, ...label, title: (label.title ?? note.title) || null, revision: note.revision + 1 });
    this.#tell(place, "LABELED", by, thread, message);
    return { outcome: "EDITED" };
  }

  async refer(place: Place, thread: string, message: string, by: string, target: Reference): Promise<Edited> {
    if (await this.message(place, thread, message) === null || await this.message(place, target.thread, target.message) === null) return { outcome: "NO_MESSAGE" };
    const { notes } = this.#place(place).threads.get(thread)!;
    const note = notes.get(message) ?? UNTOUCHED;
    if (note.references.some((one) => one.thread === target.thread && one.message === target.message)) return { outcome: "EDITED" };
    if (note.references.length >= MAX_REFERENCES) return { outcome: "TOO_MANY_REFERENCES" };
    const refusal = this.#write(by);
    if (refusal !== null) return refusal;
    notes.set(message, { ...note, references: [...note.references, target] });
    this.#tell(place, "REFERENCED", by, thread, message);
    return { outcome: "EDITED" };
  }

  async markSeen(place: Place, thread: string, account: string, messages: readonly string[]): Promise<number> {
    const found = (await this.messages(place, thread, Infinity)).filter(({ id }) => messages.includes(id));
    const { seen } = this.#place(place).threads.get(thread) ?? { seen: new Map<string, Set<string>>() };
    for (const { id } of found) seen.set(account, (seen.get(account) ?? new Set()).add(id));
    return found.length;
  }

  async changes(place: Place, from: string, limit: number): Promise<Change[]> {
    return this.#place(place).changes.filter(({ id }) => this.#lives(place, id) && compareMessages(id, from) >= 0).slice(0, limit);
  }

  async moment() {
    return { now: this.#clock(), memory: this.#memory };
  }

  #editable(place: Place, thread: string, expectedRevision: number): Kept | Refusal {
    const kept = this.#place(place).threads.get(thread);
    if (kept === undefined || !this.#lives(place, kept.thread.lastMessage)) return { outcome: "NO_THREAD" };
    return kept.thread.revision === expectedRevision ? kept : { outcome: "REVISION_CONFLICT", revision: kept.thread.revision };
  }

  /** Counts the writing of this account, or gives the refusal. */
  #write(account: string, text = ""): Refusal | null {
    const now = this.#clock();
    const written = (this.#written.get(account) ?? []).filter(({ at }) => at > now - 24 * 3600_000);
    const lastMinute = written.filter(({ at }) => at > now - 60_000);
    if (lastMinute.length >= MAX_WRITES_A_MINUTE) return { outcome: "TOO_MANY", waitMs: lastMinute[0]!.at + 60_000 - now };
    const bytes = Buffer.byteLength(text);
    if (written.reduce((sum, one) => sum + one.bytes, bytes) > MAX_BYTES_A_DAY) return { outcome: "TOO_MANY", waitMs: written[0]!.at + 24 * 3600_000 - now };
    this.#written.set(account, [...written, { at: now, bytes }]);
    return null;
  }

  #tell(place: Place, kind: ChangeKind, by: string, thread: string, message: string | null): void {
    this.#place(place).changes.push({ id: this.#nextId(), kind, by, thread, message });
  }

  #nextId(): string {
    return `${this.#clock()}-${this.#count += 1}`;
  }

  #place({ address }: Place): KeptPlace {
    const place = this.#places.get(address) ?? { members: [], threads: new Map<string, Kept>(), changes: [] };
    this.#places.set(address, place);
    return place;
  }

  #lives(place: Place, message: string): boolean {
    return timeOf(message) > this.#clock() - place.retentionMs;
  }
}

function newThread(): string {
  return `t-${randomUUID().replaceAll("-", "")}`;
}

function highestFirst(one: ThreadMark, other: ThreadMark): number {
  return other.rank - one.rank || (one.id < other.id ? 1 : one.id > other.id ? -1 : 0);
}
