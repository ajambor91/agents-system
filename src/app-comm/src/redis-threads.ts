/**
 * Threads in Redis. comm:v1:memory names this memory, comm:v1:talks:<account> is a ZSET of the threads of this
 * account's private talks by the time of their last message, and under comm:v1:{<place>}: lie
 *
 *   members                         SET     who belongs to a private talk; a room has no such key
 *   active                          ZSET    threads by the time of their last message
 *   priority                        ZSET    the same by importance, and then by that time
 *   changes                         STREAM  kind, by, thread, message: what happened here, never what was said
 *   sent:<account>:<number>         HASH    which message an author's number gave, and the digest of what it said
 *   t:<thread>:meta                 HASH    owner, title, createdAt, last, status, importance, revision
 *   t:<thread>:summary              HASH    text, editor, fromId, throughId, updatedAt
 *   t:<thread>:messages             STREAM  author, body, replyTo
 *   t:<thread>:ids                  ZSET    the same messages by time, to count them without reading them
 *   t:<thread>:readers              SET     accounts that have ticked anything off here
 *   t:<thread>:seen:<account>       ZSET    what they ticked off, by the time of the message
 *   t:<thread>:m:<message>:label    HASH    title, importance, revision
 *   t:<thread>:m:<message>:refs     SET     <thread>/<message> it points to
 *
 * Every key of a place has its end: that of the message, or of the last one of the thread. The marks of what was
 * seen are cleaned together with the messages, so the difference of two counts is always the number of new ones.
 */

import { createHash, randomBytes } from "node:crypto";
import { createClient } from "redis";
import { RedisLine } from "./redis-line.ts";
import { EDIT, LABEL, MARK_SEEN, POST, REFER, SUMMARIZE } from "./scripts.ts";
import {
  compareMessages, MAX_BYTES_A_DAY, MAX_REFERENCES, MAX_WRITES_A_MINUTE, TALK_RETENTION_MS, talkOf, timeOf, type Change, type Edited, type Label, type Message,
  type NewMessage, type NewTalk, type Notes, type Order, type Place, type Posted, type Reference, type Refusal, type Status, type Summary, type Thread, type ThreadEdit,
  type ThreadMark, type Threads,
} from "./threads.ts";

const MEMORY = "comm:v1:memory";
const TALKS = "comm:v1:talks:";

type Fields = Record<string, string>;
type Answer = [outcome: string, ...details: unknown[]];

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

  list(place: Place, order: Order, limit: number, before?: ThreadMark): Promise<Thread[]> {
    return this.#line.ask(async () => {
      const cut = await this.#cut(place);
      const key = `${prefix(place)}${order === "ACTIVITY" ? "active" : "priority"}`;
      // By activity the expired ones lie all at the end; by importance they lie among the others.
      const end = order === "ACTIVITY" ? `(${cut}` : "-inf";
      const threads: Thread[] = [];
      for (let last = before; ; ) {
        const [sameRank, behind] = await Promise.all([
          last === undefined ? [] : this.#client.zRangeWithScores(key, last.rank, last.rank, { BY: "SCORE", REV: true }),
          this.#client.zRangeWithScores(key, last === undefined ? "+inf" : `(${last.rank}`, end, { BY: "SCORE", REV: true, LIMIT: { offset: 0, count: limit } }),
        ]);
        const marks = [...sameRank.filter(({ value }) => value < last!.id), ...behind].slice(0, limit);
        const found = await Promise.all(marks.map(({ value }) => this.#client.hGetAll(keysOf(place, value).meta)));
        threads.push(...found.flatMap((fields, index) => threadOf(marks[index]!.value, fields, cut) ?? []));
        if (threads.length >= limit || marks.length < limit) return threads.slice(0, limit);
        const { value, score } = marks.at(-1)!;
        last = { id: value, rank: score };
      }
    });
  }

  find(place: Place, thread: string): Promise<Thread | null> {
    return this.#line.ask(async () => {
      const [cut, fields] = await Promise.all([this.#cut(place), this.#client.hGetAll(keysOf(place, thread).meta)]);
      return threadOf(thread, fields, cut);
    });
  }

  summary(place: Place, thread: string): Promise<Summary | null> {
    return this.#line.ask(async () => {
      const [cut, fields] = await Promise.all([this.#cut(place), this.#client.hGetAll(keysOf(place, thread).summary)]);
      const { text, editor, fromId, throughId, updatedAt } = fields as Fields;
      return fromId === undefined || timeOf(fromId) <= cut ? null : { text: text!, editor: editor!, fromId, throughId: throughId!, updatedAt: Number(updatedAt) };
    });
  }

  messages(place: Place, thread: string, limit: number, after?: string): Promise<Message[]> {
    return this.#line.ask(async () => {
      const cut = await this.#cut(place);
      const start = after === undefined || timeOf(after) <= cut ? `${cut + 1}-0` : `(${after}`;
      return (await this.#client.xRange(keysOf(place, thread).messages, start, "+", { COUNT: limit })).map(messageOf);
    });
  }

  unseenMessages(place: Place, thread: string, account: string, limit: number, after?: string): Promise<Message[]> {
    return this.#line.ask(async () => {
      const keys = keysOf(place, thread);
      const [cut, unseen] = await Promise.all([this.#cut(place), this.#client.zDiff([keys.ids, keys.seen(account)])]);
      const wanted = unseen.filter((id) => timeOf(id) > cut && (after === undefined || compareMessages(id, after) > 0)).sort(compareMessages).slice(0, limit);
      return (await Promise.all(wanted.map((id) => this.#client.xRange(keys.messages, id, id)))).flat().map(messageOf);
    });
  }

  message(place: Place, thread: string, message: string): Promise<Message | null> {
    return this.#line.ask(async () => {
      const [cut, found] = await Promise.all([this.#cut(place), this.#client.xRange(keysOf(place, thread).messages, message, message)]);
      return found.length === 1 && timeOf(message) > cut ? messageOf(found[0]!) : null;
    });
  }

  notes(place: Place, thread: string, messages: readonly string[]): Promise<Notes[]> {
    if (messages.length === 0) return Promise.resolve([]);
    const keys = keysOf(place, thread);
    return this.#line.ask(async () => {
      const [cut, accounts] = await Promise.all([this.#cut(place), this.#client.sMembers(keys.readers)]);
      accounts.sort();
      const [seen, labels, references] = await Promise.all([
        Promise.all(accounts.map((account) => this.#client.zmScore(keys.seen(account), [...messages]))),
        Promise.all(messages.map((message) => this.#client.hGetAll(keys.label(message)))),
        Promise.all(messages.map((message) => this.#client.sMembers(keys.references(message)))),
      ]);
      return messages.map((_, index) => {
        const { title, importance, revision } = labels[index] as Fields;
        return {
          readers: accounts.filter((_account, reader) => seen[reader]![index] !== null),
          title: title || null, importance: Number(importance ?? 0), revision: Number(revision ?? 0),
          references: references[index]!.map(referenceOf).filter((reference) => timeOf(reference.message) > cut).sort((one, other) => compareMessages(one.message, other.message)),
        };
      });
    });
  }

  countUnseen(place: Place, threads: readonly string[], account: string): Promise<number[]> {
    return this.#line.ask(async () => {
      const cut = await this.#cut(place);
      return Promise.all(threads.map(async (thread) => {
        const keys = keysOf(place, thread);
        const [all, seen] = await Promise.all([this.#client.zCount(keys.ids, `(${cut}`, "+inf"), this.#client.zCount(keys.seen(account), `(${cut}`, "+inf")]);
        return all - seen;
      }));
    });
  }

  talks(account: string, limit: number): Promise<Place[]> {
    return this.#line.ask(async () => {
      const cut = (await this.#client.time()).getTime() - TALK_RETENTION_MS;
      const threads = await this.#client.zRange(`${TALKS}${account}`, "+inf", `(${cut}`, { BY: "SCORE", REV: true, LIMIT: { offset: 0, count: limit } });
      return threads.map(talkOf);
    });
  }

  members(talk: Place): Promise<string[]> {
    return this.#line.ask(async () => (await this.#client.sMembers(`${prefix(talk)}members`)).sort());
  }

  post(place: Place, message: NewMessage): Promise<Posted> {
    const { thread, title, body, replyTo } = message;
    return this.#post(place, thread ?? newThread(), message, [thread, title, body, replyTo], `${prefix(place)}sent:`);
  }

  startTalk({ members, ...message }: NewTalk): Promise<Posted> {
    const thread = newThread();
    // Its number cannot be kept in the talk, for whoever repeats it does not know yet which talk that is.
    return this.#post(talkOf(thread), thread, { ...message, thread: null, replyTo: null }, [message.title, message.body, ...[...members].sort()], "comm:v1:{talk}:sent:", members);
  }

  async #post(place: Place, id: string, { author, thread, title, body, replyTo, clientMessageId }: NewMessage, said: (string | null)[], sent: string,
    members: readonly string[] = []): Promise<Posted> {
    const keys = keysOf(place, id);
    const answer = await this.#write(POST, place, author,
      [keys.messages, keys.ids, keys.meta, keys.readers, `${prefix(place)}active`, `${prefix(place)}priority`, `${sent}${author}:${clientMessageId}`, `${prefix(place)}members`],
      [id, thread === null ? "new" : "", title ?? "", body, replyTo ?? "", digestOf(said), keys.seen(""), TALKS, ...members]);
    return answer[0] === "POSTED" ? { outcome: answer[0], thread: answer[1] as string, message: answer[2] as string } : refusalOf(answer);
  }

  async edit(place: Place, thread: string, by: string, expectedRevision: number, edit: ThreadEdit): Promise<Edited> {
    return editedOf(await this.#write(EDIT, place, by, [keysOf(place, thread).meta, `${prefix(place)}priority`], [thread, sizeOf(edit), `${expectedRevision}`, ...fieldsOf(edit)]));
  }

  async summarize(place: Place, thread: string, expectedRevision: number, { text, editor, fromId, throughId }: Omit<Summary, "updatedAt">): Promise<Edited> {
    const keys = keysOf(place, thread);
    return editedOf(await this.#write(SUMMARIZE, place, editor, [keys.meta, keys.ids, keys.summary], [thread, text, `${expectedRevision}`, fromId, throughId]));
  }

  async label(place: Place, thread: string, message: string, by: string, expectedRevision: number, label: Label): Promise<Edited> {
    const keys = keysOf(place, thread);
    return editedOf(await this.#write(LABEL, place, by, [keys.ids, keys.label(message)], [thread, message, sizeOf(label), `${expectedRevision}`, ...fieldsOf(label)]));
  }

  async refer(place: Place, thread: string, message: string, by: string, target: Reference): Promise<Edited> {
    const keys = keysOf(place, thread);
    return editedOf(await this.#write(REFER, place, by, [keys.ids, keys.references(message), keysOf(place, target.thread).ids],
      [thread, message, target.thread, target.message, `${MAX_REFERENCES}`]));
  }

  markSeen(place: Place, thread: string, account: string, messages: readonly string[]): Promise<number> {
    const keys = keysOf(place, thread);
    return this.#line.ask(async () => await this.#client.eval(MARK_SEEN, {
      keys: [keys.ids, keys.meta, keys.readers, keys.seen(account)], arguments: [account, `${place.retentionMs}`, ...new Set(messages)],
    }) as number);
  }

  changes(place: Place, from: string, limit: number): Promise<Change[]> {
    return this.#line.ask(async () => {
      const cut = await this.#cut(place);
      const found = await this.#client.xRange(`${prefix(place)}changes`, timeOf(from) > cut ? from : `${cut + 1}-0`, "+", { COUNT: limit });
      return found.map(({ id, message }) => ({ ...message, id, message: message.message || null }) as unknown as Change);
    });
  }

  moment(): Promise<{ now: number; memory: string }> {
    return this.#line.ask(async () => {
      const [time, memory] = await Promise.all([this.#client.time(), this.#client.get(MEMORY)]);
      if (memory !== null) return { now: time.getTime(), memory };
      const name = randomBytes(8).toString("hex");
      // Somebody else may have named it in the meantime.
      return { now: time.getTime(), memory: await this.#client.set(MEMORY, name, { NX: true, GET: true }) ?? name };
    });
  }

  /** Runs a script that writes; the first keys and arguments are common to all of them, see scripts.ts. */
  #write(script: string, place: Place, account: string, keys: string[], values: string[]): Promise<Answer> {
    return this.#line.change(async () => await this.#client.eval(script, {
      keys: [`comm:v1:rate:${account}:minute`, `comm:v1:rate:${account}:day`, `${prefix(place)}changes`, ...keys],
      arguments: [account, `${place.retentionMs}`, `${MAX_WRITES_A_MINUTE}`, `${MAX_BYTES_A_DAY}`, ...values],
    }) as Answer);
  }

  /** The newest moment that has already expired in this place, by the clock that gave the messages their time. */
  async #cut(place: Place): Promise<number> {
    return (await this.#client.time()).getTime() - place.retentionMs;
  }
}

function newThread(): string {
  return `t-${randomBytes(16).toString("hex")}`;
}

function prefix(place: Place): string {
  return `comm:v1:{${place.address}}:`;
}

function keysOf(place: Place, thread: string) {
  const beginning = `${prefix(place)}t:${thread}:`;
  return {
    meta: `${beginning}meta`, summary: `${beginning}summary`, messages: `${beginning}messages`, ids: `${beginning}ids`, readers: `${beginning}readers`,
    seen: (account: string) => `${beginning}seen:${account}`,
    label: (message: string) => `${beginning}m:${message}:label`, references: (message: string) => `${beginning}m:${message}:refs`,
  };
}

/** null when the thread has expired, whether or not Redis has already cleaned it away. */
function threadOf(id: string, { owner, title, createdAt, last, status, importance, revision }: Fields, cut: number): Thread | null {
  if (last === undefined || timeOf(last) <= cut) return null;
  return {
    id, title: title || null, owner: owner!, createdAt: Number(createdAt), lastMessage: last, status: status as Status, importance: Number(importance), revision: Number(revision),
  };
}

function messageOf({ id, message }: { id: unknown; message: Record<string, unknown> }): Message {
  const { author, body, replyTo } = message as Fields;
  return { id: id as string, author: author!, body: body!, replyTo: replyTo || null };
}

function referenceOf(written: string): Reference {
  const [thread, message] = written.split("/");
  return { thread: thread!, message: message! };
}

function fieldsOf(edit: ThreadEdit): string[] {
  return Object.entries(edit).flatMap(([name, value]) => [name, `${value}`]);
}

function sizeOf({ title = "" }: ThreadEdit): string {
  return `${Buffer.byteLength(title)}`;
}

function editedOf(answer: Answer): Edited {
  return answer[0] === "EDITED" ? { outcome: answer[0] } : refusalOf(answer);
}

function refusalOf([outcome, detail]: Answer): Refusal {
  switch (outcome) {
    case "TOO_MANY": return { outcome, waitMs: detail as number };
    case "REVISION_CONFLICT": return { outcome, revision: detail as number };
    default: return { outcome } as Refusal;
  }
}

function digestOf(content: readonly (string | null)[]): string {
  return createHash("sha256").update(JSON.stringify(content)).digest("hex");
}
