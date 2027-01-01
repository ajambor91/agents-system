import type { Clock, Gate } from "shared-auth";
import { OperationError, type Operations } from "shared-service";
import type { Letter, LetterHead, Letters, Side } from "./letters.ts";

const BOX = "data/mail/box";
const SENT = "data/mail/sent";
const MAX_SUBJECT = 200;
const MAX_TEXT = 100_000;
const MAX_PAGE = 100;
/** Without a colon, which parts the sender from the number in the id of a letter. */
const MESSAGE_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

export const schema = /* GraphQL */ `
  type LetterHead { id: ID!, from: String!, to: String!, subject: String!, sentAt: Int!, seenAt: Int }
  type Letter { id: ID!, from: String!, to: String!, subject: String!, text: String!, sentAt: Int!, seenAt: Int }
  "Newest first. next, given as before, brings the following page; null on the last one."
  type LetterPage { items: [LetterHead!]!, next: ID }
  type Query {
    box(account: String!, onlyUnseen: Boolean!, before: ID, first: Int! = 50): LetterPage!
    sent(account: String!, before: ID, first: Int! = 50): LetterPage!
    "From the caller's own box or sent by the caller. Reading changes nothing."
    letter(id: ID!): Letter!
  }
  type Mutation {
    "The sender is whoever sealed the request. Under a clientMessageId already used the first letter comes back, or CONFLICT when this one says something else."
    sendLetter(to: String!, subject: String!, text: String!, clientMessageId: ID!): Letter!
    "Ticks off a letter in the caller's own box."
    markLetterSeen(id: ID!): Boolean!
  }
`;

export function operations(letters: Letters, gate: Pick<Gate, "knows">, clock: Clock): Operations {
  return {
    box: {
      action: "read",
      resource: ({ account }) => `${BOX}/${account}`,
      run: ({ account, onlyUnseen, before, first }) => page(letters, "to", account, onlyUnseen, before, first),
    },
    sent: {
      action: "read",
      resource: ({ account }) => `${SENT}/${account}`,
      run: ({ account, before, first }) => page(letters, "from", account, false, before, first),
    },
    letter: {
      action: "read",
      resource: ({ id }, subject) => `${sideOf(id, subject) === "from" ? SENT : BOX}/${subject}`,
      run: ({ id }, { subject }) => find(letters, sideOf(id, subject), subject, id),
    },
    sendLetter: {
      action: "append",
      resource: ({ to }) => `${BOX}/${to}`,
      run: async ({ to, subject, text, clientMessageId }, caller) => {
        if (!MESSAGE_ID.test(clientMessageId)) {
          throw new OperationError("BAD_VALUE", "Numer wiadomości może mieć do 64 znaków: litery bez ogonków, cyfry, kropki, podkreślenia i myślniki, a na początku literę albo cyfrę");
        }
        if (subject.trim() === "" || subject.length > MAX_SUBJECT) throw new OperationError("BAD_VALUE", `Temat musi mieć od 1 do ${MAX_SUBJECT} znaków`);
        if (text.trim() === "" || text.length > MAX_TEXT) throw new OperationError("BAD_VALUE", `List musi mieć od 1 do ${MAX_TEXT} znaków`);
        if (!gate.knows(to)) throw new OperationError("NO_SUCH_AGENT", `Nie ma tu konta ${to}, więc nikt by tego listu nie odebrał`);
        const letter: Letter = { id: `${caller.subject}:${clientMessageId}`, from: caller.subject, to, subject: subject.trim(), text, sentAt: clock(), seenAt: null };
        const kept = await letters.send(letter);
        if (kept.to !== letter.to || kept.subject !== letter.subject || kept.text !== letter.text) {
          throw new OperationError("CONFLICT", `Ten list nie został wysłany: pod numerem ${clientMessageId} jest już inny, ${kept.id}`);
        }
        return kept;
      },
    },
    markLetterSeen: {
      action: "change",
      resource: (_args, subject) => `${BOX}/${subject}`,
      run: async ({ id }, { subject }) => {
        if (!await letters.markSeen(subject, id, clock())) throw notFound("to", subject, id);
        return true;
      },
    },
  };
}

/** A letter's id begins with its sender, so the id itself says among which letters of this account to look. */
function sideOf(id: string, subject: string): Side {
  return id.startsWith(`${subject}:`) ? "from" : "to";
}

async function page(letters: Letters, side: Side, account: string, onlyUnseen: boolean, before: string | null | undefined, first: number) {
  if (first < 1 || first > MAX_PAGE) throw new OperationError("BAD_VALUE", `Strona ma od 1 do ${MAX_PAGE} listów`);
  const last: LetterHead | undefined = before == null ? undefined : await find(letters, side, account, before);
  // One more than asked for tells whether any older one is left.
  const found = await letters.list(side, account, onlyUnseen, first + 1, last);
  return { items: found.slice(0, first), next: found.length > first ? found[first - 1]!.id : null };
}

async function find(letters: Letters, side: Side, account: string, id: string): Promise<Letter> {
  const letter = await letters.find(side, account, id);
  if (letter === null) throw notFound(side, account, id);
  return letter;
}

function notFound(side: Side, account: string, id: string): OperationError {
  return new OperationError("NOT_FOUND", side === "to" ? `W skrzynce ${account} nie ma listu ${id}` : `Wśród listów wysłanych przez ${account} nie ma ${id}`);
}
