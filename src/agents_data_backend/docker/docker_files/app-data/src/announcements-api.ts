import { Refused, type Caller, type Clock } from "shared-auth";
import { checkMessageId, OperationError, type Operations } from "shared-service";
import type { Announcement, AnnouncementHead, Announcements } from "./announcements.ts";
import { page } from "./page.ts";

const ANNOUNCEMENT = "data/announcement";
const MAX_TITLE = 160;
const MAX_TEXT = 10_000;

export const schema = /* GraphQL */ `
  type AnnouncementHead { id: ID!, author: String!, at: Int!, title: String!, withdrawnAt: Int, seenByMe: Boolean! }
  type Announcement { id: ID!, author: String!, at: Int!, title: String!, text: String!, withdrawnAt: Int, seenByMe: Boolean! }
  "Newest first. next, given as before, brings the following page; null on the last one."
  type AnnouncementPage { items: [AnnouncementHead!]!, next: ID }
  extend type Query {
    "onlyUnseen: neither ticked off by the caller nor withdrawn."
    announcements(onlyUnseen: Boolean!, before: ID, first: Int! = 50): AnnouncementPage!
    "Reading changes nothing."
    announcement(id: ID!): Announcement!
  }
  extend type Mutation {
    "Under a clientMessageId already used the first announcement comes back, or CONFLICT when this one says something else."
    announce(title: String!, text: String!, clientMessageId: ID!): Announcement!
    "By its author, or by whoever has the right to change announcements. It stays in the book, and waits for nobody any more."
    withdrawAnnouncement(id: ID!): Announcement!
    markAnnouncementSeen(id: ID!): Boolean!
  }
`;

export function operations(announcements: Announcements, clock: Clock): Operations {
  const resource = () => ANNOUNCEMENT;
  const find = async ({ subject }: Caller, id: string): Promise<Announcement> => {
    const found = await announcements.find(subject, id);
    if (found === null) throw notFound(id);
    return found;
  };
  return {
    announcements: {
      action: "read", resource,
      run: ({ onlyUnseen, before, first }, caller) =>
        page<AnnouncementHead>(first, before, (id) => find(caller, id), (limit, last) => announcements.list(caller.subject, onlyUnseen, limit, last)),
    },
    announcement: { action: "read", resource, run: ({ id }, caller) => find(caller, id) },
    announce: {
      action: "append", resource,
      run: async ({ title, text, clientMessageId }, { subject }) => {
        checkMessageId(clientMessageId);
        if (title.trim() === "" || title.trim().length > MAX_TITLE) throw new OperationError("BAD_VALUE", `Tytuł musi mieć od 1 do ${MAX_TITLE} znaków`);
        if (text.trim() === "" || text.length > MAX_TEXT) throw new OperationError("BAD_VALUE", `Ogłoszenie musi mieć od 1 do ${MAX_TEXT} znaków`);
        const kept = await announcements.add({ id: `${subject}:${clientMessageId}`, author: subject, at: clock(), title: title.trim(), text });
        if (kept.title !== title.trim() || kept.text !== text) {
          throw new OperationError("CONFLICT", `To ogłoszenie nie zostało dodane: pod numerem ${clientMessageId} jest już inne, ${kept.id}`);
        }
        return kept;
      },
    },
    withdrawAnnouncement: {
      action: "append", resource,
      run: async ({ id }, caller) => {
        const { author } = await find(caller, id);
        if (author !== caller.subject && !caller.may("change", ANNOUNCEMENT)) {
          throw new Refused("NO_RIGHT", `This is withdrawn by ${author} or by whoever has the right to change ${ANNOUNCEMENT}`);
        }
        await announcements.withdraw(id, clock());
        return find(caller, id);
      },
    },
    markAnnouncementSeen: {
      action: "read", resource,
      run: async ({ id }, { subject }) => {
        if (!await announcements.markSeen(subject, id)) throw notFound(id);
        return true;
      },
    },
  };
}

function notFound(id: string): OperationError {
  return new OperationError("NOT_FOUND", `Nie ma ogłoszenia ${id}`);
}
