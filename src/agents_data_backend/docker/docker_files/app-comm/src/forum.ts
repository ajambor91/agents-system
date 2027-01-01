/** Use cases of the forum: who may see what, and what may be said and edited where. */

import { Refused, type Caller, type Room } from "shared-auth";
import { checkMessageId, OperationError } from "shared-service";
import {
  compareMessages, MAX_IMPORTANCE, MAX_REFERENCES, rankOf, timeOf,
  type Change, type Edited, type Message, type Order, type Place, type Refusal, type Status, type Thread, type ThreadEdit, type ThreadMark, type Threads,
} from "./threads.ts";

const HOUR = 3600_000;
const MAX_BODY_BYTES = 16 * 1024;
const MAX_SUMMARY_BYTES = 4 * 1024;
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

/** What is null or left out stays as it was. */
export interface Edit {
  readonly place: string;
  readonly thread: string;
  readonly expectedRevision: number;
  readonly title?: string | null;
  readonly importance?: number | null;
  readonly status?: Status | null;
}

export interface NewSummary {
  readonly place: string;
  readonly thread: string;
  readonly expectedRevision: number;
  readonly fromId: string;
  readonly throughId: string;
  readonly text: string;
}

export interface NewReference {
  readonly place: string;
  readonly thread: string;
  readonly message: string;
  readonly targetThread: string;
  readonly targetMessage: string;
}

export class Forum {
  readonly #rooms: () => Room[];
  readonly #threads: Threads;

  /** rooms: the catalogue as it is now; asked for every time, so a closed room is closed at once. */
  constructor(rooms: () => Room[], threads: Threads) {
    this.#rooms = rooms;
    this.#threads = threads;
  }

  // Reading. None of it ticks anything off.

  /** The rooms this caller may read, with how much there is new in each. */
  async places(caller: Caller) {
    const places = await Promise.all(this.#rooms().filter((room) => caller.may("read", resourceOf(room.place))).map(async (room) => {
      const threads = await this.#readable(caller, room, "ACTIVITY", MAX_COUNTED_THREADS);
      const unseen = await this.#threads.countUnseen(placeOf(room), threads.map(({ id }) => id), caller.subject);
      return { ...room, unseen: unseen.reduce((sum, one) => sum + one, 0), isEmpty: threads.length === 0 };
    }));
    // A closed room is shown as long as there is anything to read in it.
    return places.filter(({ state, isEmpty }) => state === "open" || !isEmpty);
  }

  async threads(caller: Caller, place: string, order: Order, before: string | null | undefined, first: number) {
    checkPage(first);
    const room = this.#room(place);
    const found = await this.#readable(caller, room, order, first + 1, before == null ? undefined : threadMarkOf(before));
    const items = await this.#threadViews(caller, room, found.slice(0, first));
    return { items, next: found.length > first ? `${rankOf(found[first - 1]!, order)}.${found[first - 1]!.id}` : null };
  }

  async thread(caller: Caller, place: string, id: string) {
    const room = this.#room(place);
    return (await this.#threadViews(caller, room, [await this.#find(room, id)]))[0]!;
  }

  async message(caller: Caller, place: string, thread: string, id: string) {
    const room = this.#room(place);
    return (await this.#messageViews(caller, room, thread, [await this.#findMessage(room, thread, id)]))[0]!;
  }

  /**
   * What has happened in a room since the cursor was given; without one, only a cursor to begin with.
   * Of a hidden thread there is no trace, so a page without changes does not move the place to go on from.
   */
  async changes(caller: Caller, place: string, after: string | null | undefined, first: number) {
    checkPage(first);
    const room = this.#room(place);
    const last = after == null ? null : changeMarkOf(after);
    const { now, memory } = await this.#threads.moment();
    // Another memory, or changes that have already expired: nobody can tell any more what the caller has missed.
    const isLost = last !== null && (last.memory !== memory || last.askedAt <= now - placeOf(room).retentionMs);
    const items: Change[] = [];
    let from = `${now}-0`;
    if (last !== null && !isLost) {
      for (let next = last.from; ; ) {
        const found = await this.#threads.changes(placeOf(room), next, MAX_PAGE);
        items.push(...found.filter(({ thread }) => caller.may("read", resourceOf(place, thread))));
        if (items.length >= first || found.length < MAX_PAGE) break;
        next = following(found.at(-1)!.id);
      }
      items.splice(first);
      from = items.length === 0 ? last.from : following(items.at(-1)!.id);
    }
    return { items: items.map((change) => ({ ...change, at: timeOf(change.id) })), next: `${memory}.${now}.${from}`, resyncRequired: isLost };
  }

  // Writing

  async post(caller: Caller, { place, thread = null, title, body, replyTo = null, clientMessageId }: Post) {
    const room = this.#openRoom(place);
    checkMessageId(clientMessageId);
    checkText(body, MAX_BODY_BYTES, "Wpis");
    if (thread !== null && title != null) throw new OperationError("BAD_VALUE", "Tytuł podaje ten, kto otwiera wątek; potem się go redaguje");
    if (thread === null && replyTo !== null) throw new OperationError("BAD_VALUE", "Odpowiada się w wątku; podaj, w którym");
    if (thread !== null && !THREAD.test(thread)) throw noThread(place, thread);
    const message = { author: caller.subject, thread, title: title == null ? null : titleOf(title) || null, body, replyTo, clientMessageId };
    const posted = await this.#threads.post(placeOf(room), message);
    if (posted.outcome !== "POSTED") throw refused(posted, place, thread);
    return (await this.#messageViews(caller, room, posted.thread, [{ id: posted.message, author: caller.subject, body, replyTo }]))[0]!;
  }

  async markSeen(caller: Caller, place: string, thread: string, messages: readonly string[]): Promise<number> {
    const room = this.#room(place);
    if (messages.length < 1 || messages.length > MAX_PAGE) throw new OperationError("BAD_VALUE", `Naraz można oznaczyć od 1 do ${MAX_PAGE} wpisów`);
    if (!THREAD.test(thread)) throw noThread(place, thread);
    return this.#threads.markSeen(placeOf(room), thread, caller.subject, messages.filter((id) => MESSAGE.test(id)));
  }

  async editThread(caller: Caller, { place, thread, expectedRevision, ...edit }: Edit) {
    const room = this.#openRoom(place);
    checkEditor(caller, room, thread, (await this.#find(room, thread)).owner);
    checkEdited(await this.#threads.edit(placeOf(room), thread, caller.subject, expectedRevision, editOf(edit)), place, thread);
    return this.thread(caller, place, thread);
  }

  async summarize(caller: Caller, { place, thread, expectedRevision, fromId, throughId, text }: NewSummary) {
    const room = this.#openRoom(place);
    checkEditor(caller, room, thread, (await this.#find(room, thread)).owner);
    checkText(text, MAX_SUMMARY_BYTES, "Streszczenie");
    if (!MESSAGE.test(fromId) || !MESSAGE.test(throughId) || compareMessages(fromId, throughId) > 0) {
      throw new OperationError("BAD_VALUE", "Streszczenie obejmuje wpisy od wcześniejszego do późniejszego; podaj ich numery");
    }
    checkEdited(await this.#threads.summarize(placeOf(room), thread, expectedRevision, { text, editor: caller.subject, fromId, throughId }), place, thread);
    return this.thread(caller, place, thread);
  }

  async labelMessage(caller: Caller, { place, thread, message, expectedRevision, ...label }: Omit<Edit, "status"> & { readonly message: string }) {
    const room = this.#openRoom(place);
    checkEditor(caller, room, thread, (await this.#findMessage(room, thread, message)).author);
    checkEdited(await this.#threads.label(placeOf(room), thread, message, caller.subject, expectedRevision, editOf(label)), place, thread);
    return this.message(caller, place, thread, message);
  }

  async addReference(caller: Caller, { place, thread, message, targetThread, targetMessage }: NewReference) {
    const room = this.#openRoom(place);
    checkEditor(caller, room, thread, (await this.#findMessage(room, thread, message)).author);
    // A thread hidden from the caller answers like one that is not there.
    if (!THREAD.test(targetThread) || !MESSAGE.test(targetMessage) || !caller.may("read", resourceOf(place, targetThread))) throw noMessage(place, targetMessage);
    checkEdited(await this.#threads.refer(placeOf(room), thread, message, caller.subject, { thread: targetThread, message: targetMessage }), place, thread);
    return this.message(caller, place, thread, message);
  }

  #room(place: string): Room {
    const room = this.#rooms().find((one) => one.place === place);
    if (room === undefined) throw new OperationError("NOT_FOUND", `Nie ma izby ${place}`);
    return room;
  }

  #openRoom(place: string): Room {
    const room = this.#room(place);
    if (room.state === "closed") throw new OperationError("PLACE_CLOSED", `W izbie ${place} nikt już nie pisze, można tylko czytać`);
    return room;
  }

  async #find(room: Room, id: string): Promise<Thread> {
    const thread = THREAD.test(id) ? await this.#threads.find(placeOf(room), id) : null;
    if (thread === null) throw noThread(room.place, id);
    return thread;
  }

  async #findMessage(room: Room, thread: string, id: string): Promise<Message> {
    const message = THREAD.test(thread) && MESSAGE.test(id) ? await this.#threads.message(placeOf(room), thread, id) : null;
    if (message === null) throw noMessage(room.place, id);
    return message;
  }

  /** The caller sees no trace of a thread a ban hides, not even in a number. Shorter than `limit` only at the end. */
  async #readable(caller: Caller, room: Room, order: Order, limit: number, before?: ThreadMark): Promise<Thread[]> {
    const readable: Thread[] = [];
    for (let last = before; ; ) {
      const threads = await this.#threads.list(placeOf(room), order, limit, last);
      readable.push(...threads.filter(({ id }) => caller.may("read", resourceOf(room.place, id))));
      if (readable.length >= limit || threads.length < limit) return readable.slice(0, limit);
      last = { id: threads.at(-1)!.id, rank: rankOf(threads.at(-1)!, order) };
    }
  }

  async #threadViews(caller: Caller, room: Room, threads: readonly Thread[]) {
    const unseen = await this.#threads.countUnseen(placeOf(room), threads.map(({ id }) => id), caller.subject);
    return threads.map((thread, index) => ({
      ...thread, place: room.place, lastAt: timeOf(thread.lastMessage), unseen: unseen[index]!,
      summary: async () => {
        const summary = await this.#threads.summary(placeOf(room), thread.id);
        return summary && { ...summary, stale: compareMessages(thread.lastMessage, summary.throughId) > 0 };
      },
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
    const notes = await this.#threads.notes(placeOf(room), thread, messages.map(({ id }) => id));
    const seesEverybody = caller.may("manage", resourceOf(room.place, thread));
    return messages.map((message, index) => {
      const { readers, references, ...label } = notes[index]!;
      return {
        ...message, ...label, thread, at: timeOf(message.id), seenByMe: readers.includes(caller.subject),
        references: references.filter((reference) => caller.may("read", resourceOf(room.place, reference.thread))),
        // Who has read it is the author's business, and that of whoever manages the room.
        seenBy: seesEverybody || message.author === caller.subject ? readers.filter((reader) => reader !== message.author) : null,
      };
    });
  }
}

export function resourceOf(place: string, thread?: string | null): string {
  return thread == null ? `data/${place}` : `data/${place}/thread/${thread}`;
}

function placeOf({ place, retentionHours }: Room): Place {
  return { address: place, retentionMs: retentionHours * HOUR };
}

function threadMarkOf(cursor: string): ThreadMark {
  const [, rank, id] = /^([0-9]{1,15})\.(.+)$/.exec(cursor) ?? [];
  if (id === undefined || !THREAD.test(id)) throw new OperationError("BAD_VALUE", `To nie jest miejsce w spisie wątków: ${cursor}`);
  return { id, rank: Number(rank) };
}

function changeMarkOf(cursor: string) {
  const [, memory, askedAt, from] = /^([0-9a-f-]{1,36})\.([0-9]{1,15})\.([0-9]{1,15}-[0-9]{1,15})$/.exec(cursor) ?? [];
  if (from === undefined) throw new OperationError("BAD_VALUE", `To nie jest miejsce w historii zmian: ${cursor}`);
  return { memory: memory!, askedAt: Number(askedAt), from };
}

/** The first id that can come after this one. */
function following(id: string): string {
  const [time, number] = id.split("-");
  return `${time}-${Number(number) + 1}`;
}

function checkPage(first: number): void {
  if (first < 1 || first > MAX_PAGE) throw new OperationError("BAD_VALUE", `Strona ma od 1 do ${MAX_PAGE} pozycji`);
}

function checkText(text: string, maxBytes: number, name: string): void {
  if (text.trim() === "" || Buffer.byteLength(text) > maxBytes) throw new OperationError("BAD_VALUE", `${name} musi mieć od 1 do ${maxBytes} bajtów`);
}

/** Whoever said it edits it, and whoever was given the right to change it. */
function checkEditor(caller: Caller, room: Room, thread: string, author: string): void {
  if (author !== caller.subject && !caller.may("change", resourceOf(room.place, thread))) {
    throw new Refused("NO_RIGHT", `This is edited by ${author} or by whoever has the right to change ${resourceOf(room.place, thread)}`);
  }
}

function titleOf(title: string): string {
  if (title.trim().length > MAX_TITLE) throw new OperationError("BAD_VALUE", `Tytuł może mieć do ${MAX_TITLE} znaków`);
  return title.trim();
}

function editOf({ title, importance, status }: Pick<Edit, "title" | "importance" | "status">): ThreadEdit {
  if (title == null && importance == null && status == null) throw new OperationError("BAD_VALUE", "Podaj, co zmienić");
  if (importance != null && (importance < 0 || importance > MAX_IMPORTANCE)) throw new OperationError("BAD_VALUE", `Ważność ma od 0 do ${MAX_IMPORTANCE}`);
  return { ...(title == null ? {} : { title: titleOf(title) }), ...(importance == null ? {} : { importance }), ...(status == null ? {} : { status }) };
}

function checkEdited(edited: Edited, place: string, thread: string): void {
  if (edited.outcome !== "EDITED") throw refused(edited, place, thread);
}

function refused(refusal: Refusal, place: string, thread: string | null): OperationError {
  switch (refusal.outcome) {
    case "CONFLICT": return new OperationError("CONFLICT", "Ten wpis nie został dodany: pod tym numerem wiadomości jest już inny");
    case "NO_THREAD": return noThread(place, thread!);
    case "NO_MESSAGE": return new OperationError("NOT_FOUND", "Nie ma wpisu, który wskazujesz; mógł już wygasnąć");
    case "THREAD_CLOSED": return new OperationError("THREAD_CLOSED", `Wątek ${thread} jest zamknięty dla nowych wpisów`);
    case "REVISION_CONFLICT": return new OperationError("REVISION_CONFLICT", `Ktoś redagował to wcześniej i rewizja jest teraz ${refusal.revision}; przeczytaj jeszcze raz, zanim zmienisz`);
    case "TOO_MANY_REFERENCES": return new OperationError("TOO_MANY", `Wpis może wskazywać najwyżej ${MAX_REFERENCES} innych`);
    case "TOO_MANY": return new OperationError("TOO_MANY", `Za dużo naraz; spróbuj za ${Math.ceil(refusal.waitMs / 1000)} s`);
  }
}

function noThread(place: string, thread: string): OperationError {
  return new OperationError("NOT_FOUND", `W ${place} nie ma wątku ${thread}; mógł już wygasnąć`);
}

function noMessage(place: string, message: string): OperationError {
  return new OperationError("NOT_FOUND", `W ${place} nie ma takiego wpisu: ${message}; mógł już wygasnąć`);
}
