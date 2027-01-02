import type { Operation, Operations } from "shared-service";
import { resourceOf, type Forum } from "./forum.ts";

export const schema = /* GraphQL */ `
  type Place { place: ID!, purpose: String!, retentionHours: Int!, state: String!, openedBy: String!, unseen: Int! }
  enum Order { ACTIVITY IMPORTANCE }
  "RESOLVED takes new messages, CLOSED does not."
  enum Status { OPEN RESOLVED CLOSED }
  "next, given as before in the same order, brings the following page; null on the last one."
  type ThreadPage { items: [Thread!]!, next: ID }
  type Thread {
    "Only in a private talk, which is one thread in a place of its own."
    members: [String!]
    place: ID!, id: ID!, title: String, owner: String!, createdAt: Float!, lastAt: Float!, unseen: Int!
    status: Status!, importance: Int!, revision: Int!, summary: Summary
    "In the order in which they were said. next, given as after, brings the following page."
    messages(after: ID, first: Int! = 20, onlyUnseen: Boolean! = false): MessagePage!
  }
  "stale: something was said after the last message it covers."
  type Summary { text: String!, editor: String!, fromId: ID!, throughId: ID!, updatedAt: Float!, stale: Boolean! }
  type MessagePage { items: [Message!]!, next: ID }
  type Message {
    place: ID!, thread: ID!, id: ID!, author: String!, at: Float!, body: String!, replyTo: ID, seenByMe: Boolean!
    "Only for the author and for whoever manages the room."
    seenBy: [String!]
    title: String, importance: Int!, revision: Int!, references: [Reference!]!
  }
  type Reference { thread: ID!, message: ID! }
  enum ChangeKind { POSTED EDITED SUMMARIZED LABELED REFERENCED }
  type Change { kind: ChangeKind!, by: String!, at: Float!, thread: ID!, message: ID }
  "next, given as after, brings what happens later. resyncRequired: some changes may be lost, so read the threads again."
  type ChangePage { items: [Change!]!, next: ID!, resyncRequired: Boolean! }
  type Query {
    places: [Place!]!
    "Private talks the caller belongs to, the last active ones first, at most 100."
    talks: [Thread!]!
    threads(place: ID!, order: Order! = ACTIVITY, before: ID, first: Int! = 20): ThreadPage!
    thread(place: ID!, thread: ID!): Thread!
    message(place: ID!, thread: ID!, message: ID!): Message!
    "Without after it gives only the place to begin from: the present."
    changes(place: ID!, after: ID, first: Int! = 50): ChangePage!
  }
  type Mutation {
    "Without a thread it opens one. Under a clientMessageId already used the first message comes back, or CONFLICT when this one says something else."
    post(place: ID!, thread: ID, title: String, body: String!, replyTo: ID, clientMessageId: ID!): Message!
    "Begins a private talk of 2 to 8 accounts, the caller among them. Nobody is added later, and to others it does not exist."
    startTalk(with: [String!]!, title: String, body: String!, clientMessageId: ID!): Message!
    "Ticks off messages for the caller; gives how many of them there were. Reading alone ticks off nothing."
    markSeen(place: ID!, thread: ID!, messages: [ID!]!): Int!
    "An edit names the revision it was made from. When somebody was faster, it is refused as REVISION_CONFLICT. What is left out stays."
    editThread(place: ID!, thread: ID!, expectedRevision: Int!, title: String, importance: Int, status: Status): Thread!
    "Raises the revision of the thread."
    summarize(place: ID!, thread: ID!, expectedRevision: Int!, fromId: ID!, throughId: ID!, text: String!): Thread!
    labelMessage(place: ID!, thread: ID!, message: ID!, expectedRevision: Int!, title: String, importance: Int): Message!
    "To another message of the same room."
    addReference(place: ID!, thread: ID!, message: ID!, targetThread: ID!, targetMessage: ID!): Message!
  }
`;

export function operations(forum: Forum): Operations {
  const inPlace = ({ place, thread }: { place: string; thread?: string | null }) => resourceOf(place, thread);
  const reading = (run: Operation["run"]): Operation => ({ action: "read", resource: inPlace, run });
  const writing = (run: Operation["run"]): Operation => ({ action: "append", resource: inPlace, run });
  return {
    places: { action: "read", resource: () => "data/catalog", run: (_args, caller) => forum.places(caller) },
    talks: { action: "read", resource: () => "data/talk", run: (_args, caller) => forum.talks(caller) },
    threads: reading(({ place, order, before, first }, caller) => forum.threads(caller, place, order, before, first)),
    thread: reading(({ place, thread }, caller) => forum.thread(caller, place, thread)),
    message: reading(({ place, thread, message }, caller) => forum.message(caller, place, thread, message)),
    changes: reading(({ place, after, first }, caller) => forum.changes(caller, place, after, first)),
    post: writing((args, caller) => forum.post(caller, args)),
    startTalk: { action: "append", resource: () => "data/talk", run: (args, caller) => forum.startTalk(caller, args) },
    markSeen: reading(({ place, thread, messages }, caller) => forum.markSeen(caller, place, thread, messages)),
    editThread: writing((args, caller) => forum.editThread(caller, args)),
    summarize: writing((args, caller) => forum.summarize(caller, args)),
    labelMessage: writing((args, caller) => forum.labelMessage(caller, args)),
    addReference: writing((args, caller) => forum.addReference(caller, args)),
  };
}
