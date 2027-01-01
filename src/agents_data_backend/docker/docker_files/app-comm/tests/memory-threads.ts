import { randomUUID } from "node:crypto";
import {
  compareMessages, MAX_BYTES_A_DAY, MAX_MESSAGES_A_MINUTE, timeOf, type Message, type NewMessage, type Place, type Posted, type Thread, type ThreadMark, type Threads,
} from "../src/threads.ts";

interface Kept extends Omit<Thread, "lastAt"> {
  readonly messages: Message[];
  readonly seen: Map<string, Set<string>>;
}

/** The same contract as RedisThreads, for tests without Redis. Nothing is cleaned away here, only hidden. */
export class MemoryThreads implements Threads {
  readonly #places = new Map<string, Map<string, Kept>>();
  readonly #sent = new Map<string, { content: string; thread: string; message: string }>();
  readonly #said = new Map<string, { at: number; bytes: number }[]>();
  readonly #clock: () => number;
  #count = 0;

  constructor(clock: () => number = Date.now) {
    this.#clock = clock;
  }

  async list(place: Place, limit: number, before?: ThreadMark): Promise<Thread[]> {
    return [...this.#threads(place).values()].flatMap((kept) => this.#view(place, kept) ?? [])
      .sort(newestFirst)
      .filter((thread) => before === undefined || newestFirst(before, thread) < 0)
      .slice(0, limit);
  }

  async find(place: Place, thread: string): Promise<Thread | null> {
    const kept = this.#threads(place).get(thread);
    return kept === undefined ? null : this.#view(place, kept);
  }

  async messages(place: Place, thread: string, limit: number, after?: string): Promise<Message[]> {
    return this.#standing(place, thread).filter(({ id }) => after === undefined || compareMessages(id, after) > 0).slice(0, limit);
  }

  async unseenMessages(place: Place, thread: string, account: string, limit: number, after?: string): Promise<Message[]> {
    const seen = this.#threads(place).get(thread)?.seen.get(account);
    return (await this.messages(place, thread, Infinity, after)).filter(({ id }) => !seen?.has(id)).slice(0, limit);
  }

  async message(place: Place, thread: string, message: string): Promise<Message | null> {
    return this.#standing(place, thread).find(({ id }) => id === message) ?? null;
  }

  async post(place: Place, { clientMessageId, ...message }: NewMessage): Promise<Posted> {
    const { author, title, body, replyTo } = message;
    const now = this.#clock();
    const number = `${place.address} ${author} ${clientMessageId}`;
    const sent = this.#sent.get(number);
    if (sent !== undefined && timeOf(sent.message) > now - place.retentionMs) {
      return sent.content === JSON.stringify(message) ? { outcome: "POSTED", thread: sent.thread, message: sent.message } : { outcome: "CONFLICT" };
    }
    if (message.thread !== null && await this.find(place, message.thread) === null) return { outcome: "NO_THREAD" };
    if (replyTo !== null && await this.message(place, message.thread!, replyTo) === null) return { outcome: "NO_MESSAGE" };
    const said = (this.#said.get(author) ?? []).filter(({ at }) => at > now - 24 * 3600_000);
    const lastMinute = said.filter(({ at }) => at > now - 60_000);
    if (lastMinute.length >= MAX_MESSAGES_A_MINUTE) return { outcome: "TOO_MANY", waitMs: lastMinute[0]!.at + 60_000 - now };
    const bytes = Buffer.byteLength((title ?? "") + body);
    if (said.reduce((sum, one) => sum + one.bytes, bytes) > MAX_BYTES_A_DAY) return { outcome: "TOO_MANY", waitMs: said[0]!.at + 24 * 3600_000 - now };
    this.#said.set(author, [...said, { at: now, bytes }]);

    const id = `${now}-${this.#count += 1}`;
    const thread = message.thread ?? `t-${randomUUID().replaceAll("-", "")}`;
    const kept: Kept = this.#threads(place).get(thread) ?? { id: thread, title, owner: author, createdAt: now, messages: [], seen: new Map() };
    this.#threads(place).set(thread, kept);
    kept.messages.push({ id, author, body, replyTo });
    kept.seen.set(author, (kept.seen.get(author) ?? new Set()).add(id));
    this.#sent.set(number, { content: JSON.stringify(message), thread, message: id });
    return { outcome: "POSTED", thread, message: id };
  }

  async markSeen(place: Place, thread: string, account: string, messages: readonly string[]): Promise<number> {
    const found = this.#standing(place, thread).filter(({ id }) => messages.includes(id));
    const { seen } = this.#threads(place).get(thread) ?? { seen: new Map<string, Set<string>>() };
    for (const { id } of found) seen.set(account, (seen.get(account) ?? new Set()).add(id));
    return found.length;
  }

  async countUnseen(place: Place, threads: readonly string[], account: string): Promise<number[]> {
    return Promise.all(threads.map(async (thread) => (await this.unseenMessages(place, thread, account, Infinity)).length));
  }

  async readers(place: Place, thread: string, messages: readonly string[]): Promise<string[][]> {
    const seen = [...this.#threads(place).get(thread)?.seen ?? []];
    return messages.map((id) => seen.filter(([, ids]) => ids.has(id)).map(([account]) => account).sort());
  }

  #threads({ address }: Place): Map<string, Kept> {
    const threads = this.#places.get(address) ?? new Map<string, Kept>();
    this.#places.set(address, threads);
    return threads;
  }

  #standing(place: Place, thread: string): Message[] {
    return (this.#threads(place).get(thread)?.messages ?? []).filter(({ id }) => timeOf(id) > this.#clock() - place.retentionMs);
  }

  #view(place: Place, { messages, seen, ...thread }: Kept): Thread | null {
    return this.#standing(place, thread.id).length === 0 ? null : { ...thread, lastAt: timeOf(messages.at(-1)!.id) };
  }
}

function newestFirst(one: ThreadMark, other: ThreadMark): number {
  return other.lastAt - one.lastAt || (one.id < other.id ? 1 : one.id > other.id ? -1 : 0);
}
