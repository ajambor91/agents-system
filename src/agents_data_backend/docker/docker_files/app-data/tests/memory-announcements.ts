import type { Announcement, AnnouncementHead, Announcements } from "../src/announcements.ts";

interface Kept extends Omit<Announcement, "seenByMe"> {
  readonly seenBy: readonly string[];
}

/** The same contract as MongoAnnouncements, for tests without a database. */
export class MemoryAnnouncements implements Announcements {
  readonly #announcements = new Map<string, Kept>();

  async add(announcement: Omit<Announcement, "withdrawnAt" | "seenByMe">): Promise<Announcement> {
    const kept = this.#announcements.get(announcement.id) ?? { ...announcement, withdrawnAt: null, seenBy: [announcement.author] };
    this.#announcements.set(kept.id, kept);
    return asSeenBy(announcement.author, kept);
  }

  async list(account: string, onlyUnseen: boolean, limit: number, last?: AnnouncementHead): Promise<AnnouncementHead[]> {
    return [...this.#announcements.values()].map((kept) => asSeenBy(account, kept))
      .filter((one) => (!onlyUnseen || (!one.seenByMe && one.withdrawnAt === null)) && (last === undefined || newestFirst(last, one) < 0))
      .sort(newestFirst).slice(0, limit).map(({ text, ...head }) => head);
  }

  async find(account: string, id: string): Promise<Announcement | null> {
    const kept = this.#announcements.get(id);
    return kept === undefined ? null : asSeenBy(account, kept);
  }

  async markSeen(account: string, id: string): Promise<boolean> {
    return this.#change(id, (kept) => ({ ...kept, seenBy: [...kept.seenBy, account] }));
  }

  async withdraw(id: string, at: number): Promise<boolean> {
    return this.#change(id, (kept) => ({ ...kept, withdrawnAt: kept.withdrawnAt ?? at }));
  }

  #change(id: string, change: (kept: Kept) => Kept): boolean {
    const kept = this.#announcements.get(id);
    if (kept !== undefined) this.#announcements.set(id, change(kept));
    return kept !== undefined;
  }
}

function asSeenBy(account: string, { seenBy, ...announcement }: Kept): Announcement {
  return { ...announcement, seenByMe: seenBy.includes(account) };
}

function newestFirst(one: AnnouncementHead, other: AnnouncementHead): number {
  return other.at - one.at || (one.id < other.id ? 1 : one.id > other.id ? -1 : 0);
}
