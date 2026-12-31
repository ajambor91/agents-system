import type { Clock, Gate } from "shared-auth";
import { OperationError, type Operations } from "shared-service";
import type { Letters } from "./letters.ts";

const BOX = "data/mail/box";
const SENT = "data/mail/sent";
const MAX_SUBJECT = 200;
const MAX_TEXT = 100_000;
const MAX_LIST = 200;

export const schema = /* GraphQL */ `
  type Letter { id: ID!, from: String!, to: String!, subject: String!, text: String!, sentAt: Int!, seenAt: Int }
  type Query {
    box(account: String!, onlyUnseen: Boolean!): [Letter!]!
    sent(account: String!): [Letter!]!
  }
  type Mutation {
    "Written once. The sender is whoever sealed the request."
    sendLetter(to: String!, subject: String!, text: String!): Letter!
    "Marks the letter in the caller's own box as seen."
    openLetter(id: ID!): Letter!
  }
`;

export function operations(letters: Letters, gate: Pick<Gate, "knows">, clock: Clock): Operations {
  return {
    box: { action: "read", resource: ({ account }) => `${BOX}/${account}`, run: ({ account, onlyUnseen }) => letters.list("to", account, onlyUnseen, MAX_LIST) },
    sent: { action: "read", resource: ({ account }) => `${SENT}/${account}`, run: ({ account }) => letters.list("from", account, false, MAX_LIST) },
    sendLetter: {
      action: "append",
      resource: ({ to }) => `${BOX}/${to}`,
      run: async ({ to, subject, text }, caller) => {
        if (subject.trim() === "" || subject.length > MAX_SUBJECT) throw new OperationError("BAD_VALUE", `Temat musi mieć od 1 do ${MAX_SUBJECT} znaków`);
        if (text.trim() === "" || text.length > MAX_TEXT) throw new OperationError("BAD_VALUE", `List musi mieć od 1 do ${MAX_TEXT} znaków`);
        if (!gate.knows(to)) throw new OperationError("NO_SUCH_AGENT", `Nie ma tu konta ${to}, więc nikt by tego listu nie odebrał`);
        // The number of the request is unique, and a replayed request does not come this far.
        const letter = { id: caller.document.operationId, from: caller.subject, to, subject: subject.trim(), text, sentAt: clock(), seenAt: null };
        await letters.send(letter);
        return letter;
      },
    },
    openLetter: {
      action: "change",
      resource: (_args, subject) => `${BOX}/${subject}`,
      run: async ({ id }, caller) => {
        const letter = await letters.open(caller.subject, id, clock());
        if (letter === null) throw new OperationError("NOT_FOUND", `W skrzynce ${caller.subject} nie ma listu ${id}`);
        return letter;
      },
    },
  };
}
