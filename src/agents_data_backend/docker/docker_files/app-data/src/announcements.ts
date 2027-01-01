/** Announcements for everybody. They last; a withdrawn one stays in the book with its date. */

import type { Collection } from "mongodb";
import { isDuplicate, olderThan, type Mongo } from "./mongo.ts";

/** What a list shows; the text comes only with the announcement itself. */
export interface AnnouncementHead {
  readonly id: string;
  readonly author: string;
  readonly at: number;
  readonly title: string;
  readonly withdrawnAt: number | null;
  /** Whether the account that asks has ticked it off. */
  readonly seenByMe: boolean;
}

export interface Announcement extends AnnouncementHead {
  readonly text: string;
}

export interface Announcements {
  /** What lies under this number now: this announcement, or an earlier one, which stays as it was. Its author has seen it. */
  add(announcement: Omit<Announcement, "withdrawnAt" | "seenByMe">): Promise<Announcement>;
  /** Newest first. An unseen one is neither ticked off nor withdrawn. After `last` come only the older ones. */
  list(account: string, onlyUnseen: boolean, limit: number, last?: AnnouncementHead): Promise<AnnouncementHead[]>;
  find(account: string, id: string): Promise<Announcement | null>;
  /** false when there is no such announcement. */
  markSeen(account: string, id: string): Promise<boolean>;
  /** The time of the first withdrawal stays. */
  withdraw(id: string, at: number): Promise<boolean>;
}

const HEAD = { author: 1, at: 1, title: 1, withdrawnAt: 1 };

export class MongoAnnouncements implements Announcements {
  readonly #mongo: Mongo;
  readonly #announcements: Collection<any>;

  constructor(mongo: Mongo) {
    this.#mongo = mongo;
    this.#announcements = mongo.collection("announcements", { at: -1, _id: -1 });
  }

  add({ id, ...content }: Omit<Announcement, "withdrawnAt" | "seenByMe">): Promise<Announcement> {
    return this.#mongo.line.change(async () => {
      const announcement = { _id: id, ...content, withdrawnAt: null, seenBy: [content.author] };
      try {
        await this.#announcements.insertOne(announcement);
        return fromStore(announcement);
      } catch (error) {
        if (!isDuplicate(error)) throw error;
        return fromStore(await this.#announcements.findOne({ _id: id }, { projection: { ...HEAD, text: 1, ...seenBy(content.author) } }));
      }
    });
  }

  list(account: string, onlyUnseen: boolean, limit: number, last?: AnnouncementHead): Promise<AnnouncementHead[]> {
    return this.#mongo.line.ask(async () => {
      const waiting = onlyUnseen ? { withdrawnAt: null, seenBy: { $ne: account } } : {};
      const found = await this.#announcements.find({ ...waiting, ...olderThan("at", last) }, { projection: { ...HEAD, ...seenBy(account) } })
        .sort({ at: -1, _id: -1 }).limit(limit).toArray();
      return found.map(fromStore);
    });
  }

  find(account: string, id: string): Promise<Announcement | null> {
    return this.#mongo.line.ask(async () => {
      const found = await this.#announcements.findOne({ _id: { $eq: id } }, { projection: { ...HEAD, text: 1, ...seenBy(account) } });
      return found === null ? null : fromStore(found);
    });
  }

  markSeen(account: string, id: string): Promise<boolean> {
    return this.#mongo.line.ask(async () => (await this.#announcements.updateOne({ _id: { $eq: id } }, { $addToSet: { seenBy: account } })).matchedCount === 1);
  }

  withdraw(id: string, at: number): Promise<boolean> {
    return this.#mongo.line.ask(async () =>
      (await this.#announcements.updateOne({ _id: { $eq: id } }, [{ $set: { withdrawnAt: { $ifNull: ["$withdrawnAt", at] } } }])).matchedCount === 1);
  }
}

/** Of all who have ticked it off, this account alone; who the others are is not told. */
function seenBy(account: string): object {
  return { seenBy: { $elemMatch: { $eq: account } } };
}

function fromStore({ _id, seenBy, ...content }: any): Announcement {
  return { id: _id, ...content, seenByMe: seenBy !== undefined };
}
