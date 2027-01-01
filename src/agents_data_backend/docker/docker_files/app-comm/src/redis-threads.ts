/**
 * Threads in Redis. Under comm:v1:{<place>}: lie
 *
 *   active                      ZSET    threads by the time of their last message
 *   sent:<account>:<number>     HASH    which message an author's number gave, and the digest of what it said
 *   t:<thread>:meta             HASH    owner, title, createdAt, lastAt
 *   t:<thread>:messages         STREAM  author, body, replyTo
 *   t:<thread>:ids              ZSET    the same messages by time, to count them without reading them
 *   t:<thread>:readers          SET     accounts that have ticked anything off here
 *   t:<thread>:seen:<account>   ZSET    what they ticked off, by the time of the message
 *
 * Every key has its end: the last message of the thread and the life its room gives. The marks of what was
 * seen are cleaned together with the messages, so the difference of two counts is always the number of new ones.
 */

import { createHash, randomBytes } from "node:crypto";
import { createClient } from "redis";
import { RedisLine } from "./redis-line.ts";
import { MARK_SEEN, POST } from "./scripts.ts";
import {
  compareMessages, MAX_BYTES_A_DAY, MAX_MESSAGES_A_MINUTE, timeOf, type Message, type NewMessage, type Place, type Posted, type Thread, type ThreadMark, type Threads,
} from "./threads.ts";

export class RedisThreads implements Threads {
  readonly #client: ReturnType<typeof createClient>;
  readonly #line = new RedisLine();

  /** Connects by itself, and again whenever the line breaks. Nothing waits for it: until then every question is refused. */
  constructor(url: string) {
    this.#client = createClient({ url, disableOfflineQueue: true });
    let isSilent = false;
    this.#client.on("ready", () => {
      isSilent = false;
      this.check().catch(() => undefined); // so that health knows at once, not at the next regular check
    });
    this.#client.on("error", (error: Error) => {
      if (!isSilent) console.error(`[app-comm] Redis does not answer: ${error.message}`);
      isSilent = true;
    });
    void this.#client.connect().catch(() => undefined);
  }

  get isAnswering(): boolean {
    return this.#line.isAnswering;
  }

  /** One small question, so that health tells the truth before anybody says anything. */
  check(): Promise<void> {
    return this.#line.ask(async () => void (await this.#client.ping()));
  }

  async close(): Promise<void> {
    if (this.#client.isOpen) await this.#client.disconnect();
  }

  list(place: Place, limit: number, before?: ThreadMark): Promise<Thread[]> {
    return this.#line.ask(async () => {
      const cut = await this.#cut(place);
      const key = `${prefix(place)}active`;
      const threads: Thread[] = [];
      for (let last = before; ; ) {
        const [sameTime, older] = await Promise.all([
          last === undefined ? [] : this.#client.zRangeWithScores(key, last.lastAt, last.lastAt, { BY: "SCORE", REV: true }),
          this.#client.zRangeWithScores(key, last === undefined ? "+inf" : `(${last.lastAt}`, `(${cut}`, { BY: "SCORE", REV: true, LIMIT: { offset: 0, count: limit } }),
        ]);
        const marks = [...sameTime.filter(({ value, score }) => value < last!.id && score > cut), ...older].slice(0, limit);
        const found = await Promise.all(marks.map(({ value }) => this.#client.hGetAll(`${threadPrefix(place, value)}meta`)));
        threads.push(...found.flatMap((fields, index) => threadOf(marks[index]!.value, fields) ?? []));
        if (threads.length >= limit || marks.length < limit) return threads.slice(0, limit);
        const { value, score } = marks.at(-1)!;
        last = { id: value, lastAt: score };
      }
    });
  }

  find(place: Place, thread: string): Promise<Thread | null> {
    return this.#line.ask(async () => {
      const [cut, fields] = await Promise.all([this.#cut(place), this.#client.hGetAll(`${threadPrefix(place, thread)}meta`)]);
      const found = threadOf(thread, fields);
      return found !== null && found.lastAt > cut ? found : null;
    });
  }

  messages(place: Place, thread: string, limit: number, after?: string): Promise<Message[]> {
    return this.#line.ask(async () => {
      const cut = await this.#cut(place);
      const start = after === undefined || timeOf(after) <= cut ? `${cut + 1}-0` : `(${after}`;
      return (await this.#client.xRange(`${threadPrefix(place, thread)}messages`, start, "+", { COUNT: limit })).map(messageOf);
    });
  }

  unseenMessages(place: Place, thread: string, account: string, limit: number, after?: string): Promise<Message[]> {
    return this.#line.ask(async () => {
      const keys = threadPrefix(place, thread);
      const [cut, unseen] = await Promise.all([this.#cut(place), this.#client.zDiff([`${keys}ids`, `${keys}seen:${account}`])]);
      const wanted = unseen.filter((id) => timeOf(id) > cut && (after === undefined || compareMessages(id, after) > 0)).sort(compareMessages).slice(0, limit);
      return (await Promise.all(wanted.map((id) => this.#client.xRange(`${keys}messages`, id, id)))).flat().map(messageOf);
    });
  }

  message(place: Place, thread: string, message: string): Promise<Message | null> {
    return this.#line.ask(async () => {
      const [cut, found] = await Promise.all([this.#cut(place), this.#client.xRange(`${threadPrefix(place, thread)}messages`, message, message)]);
      return found.length === 1 && timeOf(message) > cut ? messageOf(found[0]!) : null;
    });
  }

  post(place: Place, { author, thread, title, body, replyTo, clientMessageId }: NewMessage): Promise<Posted> {
    const id = thread ?? `t-${randomBytes(16).toString("hex")}`;
    const keys = threadPrefix(place, id);
    return this.#line.change(async () => {
      const [outcome, ...rest] = await this.#client.eval(POST, {
        keys: [`${keys}messages`, `${keys}ids`, `${keys}meta`, `${keys}readers`, `${prefix(place)}active`, `${prefix(place)}sent:${author}:${clientMessageId}`,
          `comm:v1:rate:${author}:minute`, `comm:v1:rate:${author}:day`],
        arguments: [author, id, thread === null ? "new" : "", title ?? "", body, replyTo ?? "", digestOf([thread, title, body, replyTo]), `${place.retentionMs}`,
          `${MAX_MESSAGES_A_MINUTE}`, `${MAX_BYTES_A_DAY}`, `${keys}seen:`],
      }) as [Posted["outcome"], ...unknown[]];
      switch (outcome) {
        case "POSTED": return { outcome, thread: rest[0] as string, message: rest[1] as string };
        case "TOO_MANY": return { outcome, waitMs: rest[0] as number };
        default: return { outcome };
      }
    });
  }

  markSeen(place: Place, thread: string, account: string, messages: readonly string[]): Promise<number> {
    const keys = threadPrefix(place, thread);
    return this.#line.ask(async () => await this.#client.eval(MARK_SEEN, {
      keys: [`${keys}ids`, `${keys}meta`, `${keys}readers`, `${keys}seen:${account}`], arguments: [account, `${place.retentionMs}`, ...new Set(messages)],
    }) as number);
  }

  countUnseen(place: Place, threads: readonly string[], account: string): Promise<number[]> {
    return this.#line.ask(async () => {
      const cut = await this.#cut(place);
      return Promise.all(threads.map(async (thread) => {
        const keys = threadPrefix(place, thread);
        const [all, seen] = await Promise.all([this.#client.zCount(`${keys}ids`, `(${cut}`, "+inf"), this.#client.zCount(`${keys}seen:${account}`, `(${cut}`, "+inf")]);
        return all - seen;
      }));
    });
  }

  readers(place: Place, thread: string, messages: readonly string[]): Promise<string[][]> {
    if (messages.length === 0) return Promise.resolve([]);
    const keys = threadPrefix(place, thread);
    return this.#line.ask(async () => {
      const accounts = (await this.#client.sMembers(`${keys}readers`)).sort();
      const seen = await Promise.all(accounts.map((account) => this.#client.zmScore(`${keys}seen:${account}`, [...messages])));
      return messages.map((_, index) => accounts.filter((_account, reader) => seen[reader]![index] !== null));
    });
  }

  /** The newest moment that has already expired in this place, by the clock that gave the messages their time. */
  async #cut(place: Place): Promise<number> {
    return (await this.#client.time()).getTime() - place.retentionMs;
  }
}

function prefix(place: Place): string {
  return `comm:v1:{${place.address}}:`;
}

function threadPrefix(place: Place, thread: string): string {
  return `${prefix(place)}t:${thread}:`;
}

/** null when Redis has already cleaned the thread away. */
function threadOf(id: string, { owner, title, createdAt, lastAt }: Record<string, string>): Thread | null {
  return owner === undefined ? null : { id, title: title || null, owner, createdAt: Number(createdAt), lastAt: Number(lastAt) };
}

function messageOf({ id, message }: { id: unknown; message: Record<string, unknown> }): Message {
  const { author, body, replyTo } = message as Record<string, string>;
  return { id: id as string, author: author!, body: body!, replyTo: replyTo || null };
}

function digestOf(content: readonly (string | null)[]): string {
  return createHash("sha256").update(JSON.stringify(content)).digest("hex");
}
