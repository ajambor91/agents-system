/** Use cases of the forum: who may see what, and what may be said and edited where. */

import { Refused, type Caller, type Room } from "shared-auth";
import { checkMessageId, OperationError } from "shared-service";
import {
  changeCursor, changeMarkOf, checkPage, checkText, editOf, isMessage, isThread, MAX_BODY_BYTES, MAX_PAGE, MAX_SUMMARY_BYTES, threadCursor, threadMarkOf, titleOf,
} from "./input.ts";
import { noMessage, noThread, refused } from "./refusals.ts";
import {
  compareMessages, rankOf, talkOf, timeOf,
  type Change, type Edited, type Message, type Order, type Place, type Status, type Thread, type ThreadMark, type Threads,
} from "./threads.ts";

const HOUR = 3600_000;
const MIN_MEMBERS = 2;
const MAX_MEMBERS = 8;
/** New messages are counted in so many threads of a room, the liveliest first. */
const MAX_COUNTED_THREADS = 500;

/** A place the caller has come into. */
interface Entered extends Place {
  /** In a closed room nobody writes any more. */
  readonly isClosed: boolean;
  readonly isTalk: boolean;
}

interface InThread {
  readonly place: string;
  readonly thread: string;
}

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

export interface StartedTalk extends Pick<Post, "title" | "body" | "clientMessageId"> {
  readonly with: readonly string[];
}

/** What is null or left out stays as it was. */
export interface Edit extends InThread {
  readonly expectedRevision: number;
  readonly title?: string | null;
  readonly importance?: number | null;
  readonly status?: Status | null;
}

export interface NewSummary extends InThread {
  readonly expectedRevision: number;
  readonly fromId: string;
  readonly throughId: string;
  readonly text: string;
}

export interface NewReference extends InThread {
  readonly message: string;
  readonly targetThread: string;
  readonly targetMessage: string;
}

export class Forum {
  readonly #rooms: () => Room[];
  readonly #threads: Threads;
  readonly #knows: (account: string) => boolean;

  /**
   * rooms: the catalogue as it is now; asked for every time, so a closed room is closed at once.
   * knows: whether there is such an account, so that nobody talks to a misspelt name.
   */
  constructor(rooms: () => Room[], threads: Threads, knows: (account: string) => boolean) {
    this.#rooms = rooms;
    this.#threads = threads;
    this.#knows = knows;
  }

  // Reading. None of it ticks anything off.

  /** The rooms this caller may read, with how much there is new in each. */
  async places(caller: Caller) {
    const places = await Promise.all(this.#rooms().filter((room) => caller.may("read", resourceOf(room.place))).map(async (room) => {
      const threads = await this.#readable(caller, placeOf(room), "ACTIVITY", MAX_COUNTED_THREADS);
      const unseen = await this.#threads.countUnseen(placeOf(room), threads.map(({ id }) => id), caller.subject);
      return { ...room, unseen: unseen.reduce((sum, one) => sum + one, 0), isEmpty: threads.length === 0 };
    }));
    // A closed room is shown as long as there is anything to read in it.
    return places.filter(({ state, isEmpty }) => state === "open" || !isEmpty);
  }

  /** The private talks this caller belongs to, the last active ones first. */
  async talks(caller: Caller) {
    const talks = await this.#threads.talks(caller.subject, MAX_PAGE);
    const views = await Promise.all(talks.map(async (place) => this.#threadViews(caller, place, await this.#readable(caller, place, "ACTIVITY", 1))));
    return views.flat();
  }

  async threads(caller: Caller, address: string, order: Order, before: string | null | undefined, first: number) {
    checkPage(first);
    const place = await this.#enter(caller, address);
    const found = await this.#readable(caller, place, order, first + 1, before == null ? undefined : threadMarkOf(before));
    const items = await this.#threadViews(caller, place, found.slice(0, first));
    return { items, next: found.length > first ? threadCursor({ id: found[first - 1]!.id, rank: rankOf(found[first - 1]!, order) }) : null };
  }

  async thread(caller: Caller, address: string, id: string) {
    const place = await this.#enter(caller, address);
    return (await this.#threadViews(caller, place, [await this.#find(place, id)]))[0]!;
  }

  async message(caller: Caller, address: string, thread: string, id: string) {
    const place = await this.#enter(caller, address);
    return (await this.#messageViews(caller, place, thread, [await this.#findMessage(place, thread, id)]))[0]!;
  }

  /**
   * What has happened in a place since the cursor was given; without one, only a cursor to begin with.
   * Of a hidden thread there is no trace, so a page without changes does not move the place to go on from.
   */
  async changes(caller: Caller, address: string, after: string | null | undefined, first: number) {
    checkPage(first);
    const place = await this.#enter(caller, address);
    const last = after == null ? null : changeMarkOf(after);
    const { now, memory } = await this.#threads.moment();
    // Another memory, or changes that have already expired: nobody can tell any more what the caller has missed.
    const isLost = last !== null && (last.memory !== memory || last.askedAt <= now - place.retentionMs);
    const items: Change[] = [];
    let from = `${now}-0`;
    if (last !== null && !isLost) {
      for (let next = last.from; ; ) {
        const found = await this.#threads.changes(place, next, MAX_PAGE);
        items.push(...found.filter(({ thread }) => caller.may("read", resourceOf(address, thread))));
        if (items.length >= first || found.length < MAX_PAGE) break;
        next = following(found.at(-1)!.id);
      }
      items.splice(first);
      from = items.length === 0 ? last.from : following(items.at(-1)!.id);
    }
    return { items: items.map((change) => ({ ...change, at: timeOf(change.id) })), next: changeCursor({ memory, askedAt: now, from }), resyncRequired: isLost };
  }

  // Writing

  async post(caller: Caller, { place: address, thread = null, title, body, replyTo = null, clientMessageId }: Post) {
    const place = await this.#enterToWrite(caller, address);
    if (thread === null && place.isTalk) throw new OperationError("BAD_VALUE", "Rozmowa prywatna ma jeden wątek; podaj go");
    if (thread !== null && title != null) throw new OperationError("BAD_VALUE", "Tytuł podaje ten, kto otwiera wątek; potem się go redaguje");
    if (thread === null && replyTo !== null) throw new OperationError("BAD_VALUE", "Odpowiada się w wątku; podaj, w którym");
    if (thread !== null && !isThread(thread)) throw noThread(address, thread);
    const message = { ...checkMessage(caller, { title, body, clientMessageId }), thread, replyTo };
    const posted = await this.#threads.post(place, message);
    if (posted.outcome !== "POSTED") throw refused(posted, address, thread ?? "");
    return (await this.#messageViews(caller, place, posted.thread, [{ ...message, id: posted.message }]))[0]!;
  }

  /** From then on only these accounts read and write there; nobody joins later. */
  async startTalk(caller: Caller, { with: others, ...first }: StartedTalk) {
    const members = [...new Set([caller.subject, ...others])];
    if (members.length < MIN_MEMBERS || members.length > MAX_MEMBERS) {
      throw new OperationError("BAD_VALUE", `W rozmowie prywatnej uczestniczy od ${MIN_MEMBERS} do ${MAX_MEMBERS} kont, razem z Tobą`);
    }
    const unknown = members.find((account) => !this.#knows(account));
    if (unknown !== undefined) throw new OperationError("NO_SUCH_AGENT", `Nie ma tu konta ${unknown}, więc nikt by z tej rozmowy nie skorzystał`);
    const message = checkMessage(caller, first);
    const started = await this.#threads.startTalk({ ...message, members });
    if (started.outcome !== "POSTED") throw refused(started, "talk", "");
    return (await this.#messageViews(caller, talkOf(started.thread), started.thread, [{ ...message, id: started.message, replyTo: null }]))[0]!;
  }

  async markSeen(caller: Caller, address: string, thread: string, messages: readonly string[]): Promise<number> {
    const place = await this.#enter(caller, address);
    if (messages.length < 1 || messages.length > MAX_PAGE) throw new OperationError("BAD_VALUE", `Naraz można oznaczyć od 1 do ${MAX_PAGE} wpisów`);
    if (!isThread(thread)) throw noThread(address, thread);
    return this.#threads.markSeen(place, thread, caller.subject, messages.filter(isMessage));
  }

  async editThread(caller: Caller, { place: address, thread, expectedRevision, ...edit }: Edit) {
    const place = await this.#enterToWrite(caller, address);
    checkEditor(caller, place, thread, (await this.#find(place, thread)).owner);
    checkEdited(await this.#threads.edit(place, thread, caller.subject, expectedRevision, editOf(edit)), address, thread);
    return this.thread(caller, address, thread);
  }

  async summarize(caller: Caller, { place: address, thread, expectedRevision, fromId, throughId, text }: NewSummary) {
    const place = await this.#enterToWrite(caller, address);
    checkEditor(caller, place, thread, (await this.#find(place, thread)).owner);
    checkText(text, MAX_SUMMARY_BYTES, "Streszczenie");
    if (!isMessage(fromId) || !isMessage(throughId) || compareMessages(fromId, throughId) > 0) {
      throw new OperationError("BAD_VALUE", "Streszczenie obejmuje wpisy od wcześniejszego do późniejszego; podaj ich numery");
    }
    checkEdited(await this.#threads.summarize(place, thread, expectedRevision, { text, editor: caller.subject, fromId, throughId }), address, thread);
    return this.thread(caller, address, thread);
  }

  async labelMessage(caller: Caller, { place: address, thread, message, expectedRevision, ...label }: Omit<Edit, "status"> & { readonly message: string }) {
    const place = await this.#enterToWrite(caller, address);
    checkEditor(caller, place, thread, (await this.#findMessage(place, thread, message)).author);
    checkEdited(await this.#threads.label(place, thread, message, caller.subject, expectedRevision, editOf(label)), address, thread);
    return this.message(caller, address, thread, message);
  }

  async addReference(caller: Caller, { place: address, thread, message, targetThread, targetMessage }: NewReference) {
    const place = await this.#enterToWrite(caller, address);
    checkEditor(caller, place, thread, (await this.#findMessage(place, thread, message)).author);
    // A thread hidden from the caller answers like one that is not there.
    if (!isThread(targetThread) || !isMessage(targetMessage) || !caller.may("read", resourceOf(address, targetThread))) throw noMessage(address, targetMessage);
    checkEdited(await this.#threads.refer(place, thread, message, caller.subject, { thread: targetThread, message: targetMessage }), address, thread);
    return this.message(caller, address, thread, message);
  }

  /** The gate has judged the right to this address; here it is found out what stands there. */
  async #enter(caller: Caller, address: string): Promise<Entered> {
    if (address.startsWith("talk/")) {
      const talk = talkOf(address.slice("talk/".length));
      // To a stranger a talk looks exactly like one that is not there.
      if (!(await this.#threads.members(talk)).includes(caller.subject)) throw new OperationError("NOT_FOUND", `Nie ma rozmowy ${address}; mogła już wygasnąć`);
      return { ...talk, isClosed: false, isTalk: true };
    }
    const room = this.#rooms().find(({ place }) => place === address);
    if (room === undefined) throw new OperationError("NOT_FOUND", `Nie ma izby ${address}`);
    return { ...placeOf(room), isClosed: room.state === "closed", isTalk: false };
  }

  async #enterToWrite(caller: Caller, address: string): Promise<Entered> {
    const place = await this.#enter(caller, address);
    if (place.isClosed) throw new OperationError("PLACE_CLOSED", `W izbie ${address} nikt już nie pisze, można tylko czytać`);
    return place;
  }

  async #find(place: Place, id: string): Promise<Thread> {
    const thread = isThread(id) ? await this.#threads.find(place, id) : null;
    if (thread === null) throw noThread(place.address, id);
    return thread;
  }

  async #findMessage(place: Place, thread: string, id: string): Promise<Message> {
    const message = isThread(thread) && isMessage(id) ? await this.#threads.message(place, thread, id) : null;
    if (message === null) throw noMessage(place.address, id);
    return message;
  }

  /** The caller sees no trace of a thread a ban hides, not even in a number. Shorter than `limit` only at the end. */
  async #readable(caller: Caller, place: Place, order: Order, limit: number, before?: ThreadMark): Promise<Thread[]> {
    const readable: Thread[] = [];
    for (let last = before; ; ) {
      const threads = await this.#threads.list(place, order, limit, last);
      readable.push(...threads.filter(({ id }) => caller.may("read", resourceOf(place.address, id))));
      if (readable.length >= limit || threads.length < limit) return readable.slice(0, limit);
      last = { id: threads.at(-1)!.id, rank: rankOf(threads.at(-1)!, order) };
    }
  }

  async #threadViews(caller: Caller, place: Place, threads: readonly Thread[]) {
    const unseen = await this.#threads.countUnseen(place, threads.map(({ id }) => id), caller.subject);
    return threads.map((thread, index) => ({
      ...thread, place: place.address, lastAt: timeOf(thread.lastMessage), unseen: unseen[index]!,
      members: async () => {
        const members = await this.#threads.members(place);
        return members.length === 0 ? null : members;
      },
      summary: async () => {
        const summary = await this.#threads.summary(place, thread.id);
        return summary && { ...summary, stale: compareMessages(thread.lastMessage, summary.throughId) > 0 };
      },
      messages: (page: PageOfMessages) => this.#messages(caller, place, thread.id, page),
    }));
  }

  async #messages(caller: Caller, place: Place, thread: string, { after, first, onlyUnseen }: PageOfMessages) {
    checkPage(first);
    if (after != null && !isMessage(after)) throw new OperationError("BAD_VALUE", `To nie jest numer wpisu: ${after}`);
    const found = onlyUnseen
      ? await this.#threads.unseenMessages(place, thread, caller.subject, first + 1, after ?? undefined)
      : await this.#threads.messages(place, thread, first + 1, after ?? undefined);
    return { items: await this.#messageViews(caller, place, thread, found.slice(0, first)), next: found.length > first ? found[first - 1]!.id : null };
  }

  async #messageViews(caller: Caller, place: Place, thread: string, messages: readonly Message[]) {
    const notes = await this.#threads.notes(place, thread, messages.map(({ id }) => id));
    const seesEverybody = caller.may("manage", resourceOf(place.address, thread));
    return messages.map(({ id, author, body, replyTo }, index) => {
      const { readers, references, ...label } = notes[index]!;
      return {
        ...label, place: place.address, thread, id, author, body, replyTo, at: timeOf(id), seenByMe: readers.includes(caller.subject),
        references: references.filter((reference) => caller.may("read", resourceOf(place.address, reference.thread))),
        // Who has read it is the author's business, and that of whoever manages the room.
        seenBy: seesEverybody || author === caller.subject ? readers.filter((reader) => reader !== author) : null,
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

/** The first id that can come after this one. */
function following(id: string): string {
  const [time, number] = id.split("-");
  return `${time}-${Number(number) + 1}`;
}

function checkMessage(caller: Caller, { title, body, clientMessageId }: Pick<Post, "title" | "body" | "clientMessageId">) {
  checkMessageId(clientMessageId);
  checkText(body, MAX_BODY_BYTES, "Wpis");
  return { author: caller.subject, title: title == null ? null : titleOf(title) || null, body, clientMessageId };
}

/** Whoever said it edits it, and whoever was given the right to change it. */
function checkEditor(caller: Caller, { address }: Place, thread: string, author: string): void {
  if (author !== caller.subject && !caller.may("change", resourceOf(address, thread))) {
    throw new Refused("NO_RIGHT", `This is edited by ${author} or by whoever has the right to change ${resourceOf(address, thread)}`);
  }
}

function checkEdited(edited: Edited, place: string, thread: string): void {
  if (edited.outcome !== "EDITED") throw refused(edited, place, thread);
}
