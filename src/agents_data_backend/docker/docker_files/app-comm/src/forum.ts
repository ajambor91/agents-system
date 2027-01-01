/** Use cases of the forum: who may see what, and what may be said where. */

import type { Caller, Room } from "shared-auth";
import { checkMessageId, OperationError } from "shared-service";
import { timeOf, type Message, type Place, type Thread, type ThreadMark, type Threads } from "./threads.ts";

const HOUR = 3600_000;
const MAX_BODY_BYTES = 16 * 1024;
const MAX_TITLE = 160;
const MAX_PAGE = 100;
/** New messages are counted in so many threads of a room, the liveliest first. */
const MAX_COUNTED_THREADS = 500;
const THREAD = /^t-[0-9a-f]{32}$/;
const MESSAGE = /^[0-9]{1,15}-[0-9]{1,15}$/;

export interface PageOfMessages {
  readonly after?: string | null;
  readonly first: number;
  readonly onlyUnseen: boolean;
}

export interface Post {
  readonly place: string;
  readonly thread?: string | null;
  readonly title?: string | null;
  readonly body: string;
  readonly replyTo?: string | null;
  readonly clientMessageId: string;
}

export class Forum {
  readonly #rooms: () => Room[];
  readonly #threads: Threads;

  /** rooms: the catalogue as it is now; asked for every time, so a closed room is closed at once. */
  constructor(rooms: () => Room[], threads: Threads) {
    this.#rooms = rooms;
    this.#threads = threads;
  }

  /** The rooms this caller may read, with how much there is new in each. */
  async places(caller: Caller) {
    const places = await Promise.all(this.#rooms().filter((room) => caller.may("read", resourceOf(room.place))).map(async (room) => {
      const threads = await this.#readable(caller, room, MAX_COUNTED_THREADS);
      const unseen = await this.#threads.countUnseen(placeOf(room), threads.map(({ id }) => id), caller.subject);
      return { ...room, unseen: unseen.reduce((sum, one) => sum + one, 0), isEmpty: threads.length === 0 };
    }));
    // A closed room is shown as long as there is anything to read in it.
    return places.filter(({ state, isEmpty }) => state === "open" || !isEmpty);
  }

  async threads(caller: Caller, place: string, before: string | null | undefined, first: number) {
    checkPage(first);
    const room = this.#room(place);
    const found = await this.#readable(caller, room, first + 1, before == null ? undefined : markOf(before));
    const items = await this.#threadViews(caller, room, found.slice(0, first));
    return { items, next: found.length > first ? `${found[first - 1]!.lastAt}.${found[first - 1]!.id}` : null };
  }

  async thread(caller: Caller, place: string, id: string) {
    const room = this.#room(place);
    const thread = THREAD.test(id) ? await this.#threads.find(placeOf(room), id) : null;
    if (thread === null) throw noThread(place, id);
    return (await this.#threadViews(caller, room, [thread]))[0]!;
  }

  async message(caller: Caller, place: string, thread: string, id: string) {
    const room = this.#room(place);
    const message = THREAD.test(thread) && MESSAGE.test(id) ? await this.#threads.message(placeOf(room), thread, id) : null;
    if (message === null) throw new OperationError("NOT_FOUND", `W ${place} nie ma takiego wpisu: ${id}; mógł już wygasnąć`);
    return (await this.#messageViews(caller, room, thread, [message]))[0]!;
  }

  async post(caller: Caller, { place, thread = null, title, body, replyTo = null, clientMessageId }: Post) {
    const room = this.#room(place);
    if (room.state === "closed") throw new OperationError("PLACE_CLOSED", `Izba ${place} jest zamknięta dla nowych wpisów`);
    checkMessageId(clientMessageId);
    const message = { author: caller.subject, thread, title: title?.trim() || null, body, replyTo, clientMessageId };
    if (body.trim() === "" || Buffer.byteLength(body) > MAX_BODY_BYTES) throw new OperationError("BAD_VALUE", `Wpis musi mieć od 1 do ${MAX_BODY_BYTES} bajtów`);
    if (message.title !== null && message.title.length > MAX_TITLE) throw new OperationError("BAD_VALUE", `Tytuł może mieć do ${MAX_TITLE} znaków`);
    if (thread !== null && message.title !== null) throw new OperationError("BAD_VALUE", "Tytuł podaje ten, kto otwiera wątek");
    if (thread === null && replyTo !== null) throw new OperationError("BAD_VALUE", "Odpowiada się w wątku; podaj, w którym");
    if (thread !== null && !THREAD.test(thread)) throw noThread(place, thread);

    const posted = await this.#threads.post(placeOf(room), message);
    switch (posted.outcome) {
      case "POSTED": return (await this.#messageViews(caller, room, posted.thread, [{ id: posted.message, author: caller.subject, body, replyTo }]))[0]!;
      case "CONFLICT": throw new OperationError("CONFLICT", `Ten wpis nie został dodany: pod numerem ${clientMessageId} jest już inny`);
      case "NO_THREAD": throw noThread(place, thread!);
      case "NO_MESSAGE": throw new OperationError("NOT_FOUND", `Nie ma wpisu ${replyTo}, na który to odpowiedź; mógł już wygasnąć`);
      case "TOO_MANY": throw new OperationError("TOO_MANY", `Za dużo naraz; spróbuj za ${Math.ceil(posted.waitMs / 1000)} s`);
    }
  }

  async markSeen(caller: Caller, place: string, thread: string, messages: readonly string[]): Promise<number> {
    const room = this.#room(place);
    if (messages.length < 1 || messages.length > MAX_PAGE) throw new OperationError("BAD_VALUE", `Naraz można oznaczyć od 1 do ${MAX_PAGE} wpisów`);
    if (!THREAD.test(thread)) throw noThread(place, thread);
    return this.#threads.markSeen(placeOf(room), thread, caller.subject, messages.filter((id) => MESSAGE.test(id)));
  }

  #room(place: string): Room {
    const room = this.#rooms().find((one) => one.place === place);
    if (room === undefined) throw new OperationError("NOT_FOUND", `Nie ma izby ${place}`);
    return room;
  }

  /** The caller sees no trace of a thread a ban hides, not even in a number. Shorter than `limit` only at the end. */
  async #readable(caller: Caller, room: Room, limit: number, before?: ThreadMark): Promise<Thread[]> {
    const readable: Thread[] = [];
    for (let last = before; ; ) {
      const threads = await this.#threads.list(placeOf(room), limit, last);
      readable.push(...threads.filter(({ id }) => caller.may("read", resourceOf(room.place, id))));
      if (readable.length >= limit || threads.length < limit) return readable.slice(0, limit);
      last = threads.at(-1)!;
    }
  }

  async #threadViews(caller: Caller, room: Room, threads: readonly Thread[]) {
    const unseen = await this.#threads.countUnseen(placeOf(room), threads.map(({ id }) => id), caller.subject);
    return threads.map((thread, index) => ({
      ...thread, place: room.place, unseen: unseen[index]!,
      messages: (page: PageOfMessages) => this.#messages(caller, room, thread.id, page),
    }));
  }

  async #messages(caller: Caller, room: Room, thread: string, { after, first, onlyUnseen }: PageOfMessages) {
    checkPage(first);
    if (after != null && !MESSAGE.test(after)) throw new OperationError("BAD_VALUE", `To nie jest numer wpisu: ${after}`);
    const place = placeOf(room);
    const found = onlyUnseen
      ? await this.#threads.unseenMessages(place, thread, caller.subject, first + 1, after ?? undefined)
      : await this.#threads.messages(place, thread, first + 1, after ?? undefined);
    return { items: await this.#messageViews(caller, room, thread, found.slice(0, first)), next: found.length > first ? found[first - 1]!.id : null };
  }

  async #messageViews(caller: Caller, room: Room, thread: string, messages: readonly Message[]) {
    const readers = await this.#threads.readers(placeOf(room), thread, messages.map(({ id }) => id));
    const seesEverybody = caller.may("manage", resourceOf(room.place, thread));
    return messages.map((message, index) => ({
      ...message, thread, at: timeOf(message.id), seenByMe: readers[index]!.includes(caller.subject),
      // Who has read it is the author's business, and that of whoever manages the room.
      seenBy: seesEverybody || message.author === caller.subject ? readers[index]!.filter((reader) => reader !== message.author) : null,
    }));
  }
}

export function resourceOf(place: string, thread?: string | null): string {
  return thread == null ? `data/${place}` : `data/${place}/thread/${thread}`;
}

function placeOf({ place, retentionHours }: Room): Place {
  return { address: place, retentionMs: retentionHours * HOUR };
}

function markOf(cursor: string): ThreadMark {
  const [, lastAt, id] = /^([0-9]{1,15})\.(.+)$/.exec(cursor) ?? [];
  if (id === undefined || !THREAD.test(id)) throw new OperationError("BAD_VALUE", `To nie jest miejsce w spisie wątków: ${cursor}`);
  return { id, lastAt: Number(lastAt) };
}

function checkPage(first: number): void {
  if (first < 1 || first > MAX_PAGE) throw new OperationError("BAD_VALUE", `Strona ma od 1 do ${MAX_PAGE} pozycji`);
}

function noThread(place: string, thread: string): OperationError {
  return new OperationError("NOT_FOUND", `W ${place} nie ma wątku ${thread}; mógł już wygasnąć`);
}
