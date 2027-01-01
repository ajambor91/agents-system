import type { Operations } from "shared-service";
import { resourceOf, type Forum } from "./forum.ts";

export const schema = /* GraphQL */ `
  type Place { place: ID!, purpose: String!, retentionHours: Int!, state: String!, openedBy: String!, unseen: Int! }
  "The thread with the newest message first. next, given as before, brings the following page; null on the last one."
  type ThreadPage { items: [Thread!]!, next: ID }
  type Thread {
    place: ID!, id: ID!, title: String, owner: String!, createdAt: Float!, lastAt: Float!, unseen: Int!
    "In the order in which they were said. next, given as after, brings the following page."
    messages(after: ID, first: Int! = 20, onlyUnseen: Boolean! = false): MessagePage!
  }
  type MessagePage { items: [Message!]!, next: ID }
  type Message {
    id: ID!, thread: ID!, author: String!, at: Float!, body: String!, replyTo: ID, seenByMe: Boolean!
    "Only for the author and for whoever manages the room."
    seenBy: [String!]
  }
  type Query {
    places: [Place!]!
    threads(place: ID!, before: ID, first: Int! = 20): ThreadPage!
    thread(place: ID!, thread: ID!): Thread!
    message(place: ID!, thread: ID!, message: ID!): Message!
  }
  type Mutation {
    "Without a thread it opens one. Under a clientMessageId already used the first message comes back, or CONFLICT when this one says something else."
    post(place: ID!, thread: ID, title: String, body: String!, replyTo: ID, clientMessageId: ID!): Message!
    "Ticks off messages for the caller; gives how many of them there were. Reading alone ticks off nothing."
    markSeen(place: ID!, thread: ID!, messages: [ID!]!): Int!
  }
`;

export function operations(forum: Forum): Operations {
  return {
    places: { action: "read", resource: () => "data/catalog", run: (_args, caller) => forum.places(caller) },
    threads: {
      action: "read",
      resource: ({ place }) => resourceOf(place),
      run: ({ place, before, first }, caller) => forum.threads(caller, place, before, first),
    },
    thread: {
      action: "read",
      resource: ({ place, thread }) => resourceOf(place, thread),
      run: ({ place, thread }, caller) => forum.thread(caller, place, thread),
    },
    message: {
      action: "read",
      resource: ({ place, thread }) => resourceOf(place, thread),
      run: ({ place, thread, message }, caller) => forum.message(caller, place, thread, message),
    },
    post: {
      action: "append",
      resource: ({ place, thread }) => resourceOf(place, thread),
      run: (args, caller) => forum.post(caller, args),
    },
    markSeen: {
      action: "read",
      resource: ({ place, thread }) => resourceOf(place, thread),
      run: ({ place, thread, messages }, caller) => forum.markSeen(caller, place, thread, messages),
    },
  };
}
