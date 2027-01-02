import { Refused, sha256Hex, type Clock, type Gate } from "shared-auth";
import { checkMessageId, OperationError, type Operations } from "shared-service";
import { checkDomain, OWN_DOMAINS } from "./domains.ts";
import { RELATIONS, type Content, type Note, type NoteHead, type Notes, type Relation } from "./notes.ts";

const MEMORY = "data/memory/agent";
const KIND = "note";
const MAX_TITLE = 160;
const MAX_TEXT = 100_000;
const MAX_RELATED = 64;
const MAX_PAGE = 100;
/** How long the number and the time given for a new note may wait for the signature. */
const MAX_WAIT_SECONDS = 60;
/** Notes looked through at once, while those that somebody replaced or closed are left out of a page. */
const BATCH = 200;
/** After these two a note leaves the list. A note is never hidden by what merely criticises it. */
const HIDING: readonly Relation[] = ["replaces", "closes"];

export const schema = /* GraphQL */ `
  "What a later note says about this one."
  type Later { relation: String!, by: Int! }
  type NoteHead { id: Int!, at: Int!, domain: String!, title: String!, later: [Later!]! }
  "Newest first. next, given as before, brings the following page; null on the last one."
  type NotePage { items: [NoteHead!]!, next: Int }
  type Note {
    id: Int!, at: Int!, domain: String!, title: String!, text: String!
    corrects: [Int!]!, replaces: [Int!]!, disputes: [Int!]!, closes: [Int!]!, later: [Later!]!
    "Why the signature does not hold for this note as it lies here now; null when it holds."
    flaw: String
  }
  type Turn { id: Int!, at: Int! }
  type Domain { name: String!, purpose: String!, notes: Int! }
  "missing: how many numbers below the highest one have no note."
  type Memory { domains: [Domain!]!, missing: Int! }
  input Seal { kid: String!, payload: String!, signature: String! }
  "Everybody's own memory. No operation takes the name of an account, so none reaches the memory of another."
  type Query {
    "The number and the time that the next note has to be signed with."
    nextNote: Turn!
    note(id: Int!): Note!
    "Without those replaced or closed, unless withHidden."
    notes(domain: String, withHidden: Boolean!, before: Int, first: Int! = 50): NotePage!
    memory: Memory!
  }
  type Mutation {
    "seal: a record with what nextNote gave, over JSON.stringify of { domain, title, text, corrects, replaces, disputes, closes }. OUT_OF_TURN: ask nextNote again. Under a clientMessageId already used the first note comes back, or CONFLICT when this one says something else."
    remember(
      domain: String!, title: String!, text: String!, corrects: [Int!]!, replaces: [Int!]!, disputes: [Int!]!, closes: [Int!]!
      clientMessageId: ID!, seal: Seal!
    ): NoteHead!
  }
`;

export function operations(notes: Notes, gate: Pick<Gate, "openRecord">, clock: Clock): Operations {
  const own = (_args: unknown, subject: string) => `${MEMORY}/${subject}`;
  return {
    nextNote: { action: "read", resource: own, run: async (_args, { subject }) => ({ id: await notes.last(subject) + 1, at: clock() }) },
    note: {
      action: "read",
      resource: own,
      run: async ({ id }, { subject }) => {
        const note = await notes.find(subject, id);
        if (note === null) throw new OperationError("NOT_FOUND", `Nie ma w Twojej pamięci notatki ${id}`);
        return { ...note.content, id, at: note.at, later: (await laterOn(notes, subject, [id])).get(id), flaw: flawOf(gate, subject, note) };
      },
    },
    notes: {
      action: "read",
      resource: own,
      run: async ({ domain, withHidden, before, first }, { subject }) => {
        if (first < 1 || first > MAX_PAGE) throw new OperationError("BAD_VALUE", `Strona ma od 1 do ${MAX_PAGE} pozycji`);
        if (domain != null) checkDomain(domain);
        // One more than asked for tells whether any older one is left.
        const found = await visible(notes, subject, domain ?? undefined, withHidden, before ?? Number.MAX_SAFE_INTEGER, first + 1);
        return { items: found.slice(0, first), next: found.length > first ? found[first - 1]!.id : null };
      },
    },
    memory: {
      action: "read",
      resource: own,
      run: async (_args, { subject }) => {
        const counts = await notes.count(subject);
        const all = counts.reduce((sum, count) => sum + count.notes, 0);
        return {
          domains: OWN_DOMAINS.map((domain) => ({ ...domain, notes: counts.find((count) => count.domain === domain.name)?.notes ?? 0 })),
          missing: Math.max(0, ...counts.map((count) => count.last)) - all,
        };
      },
    },
    remember: {
      action: "append",
      resource: own,
      run: async ({ domain, title, text, corrects, replaces, disputes, closes, clientMessageId, seal }, { subject }) => {
        const content: Content = { domain, title, text, corrects, replaces, disputes, closes };
        checkMessageId(clientMessageId);
        checkContent(content);
        const record = gate.openRecord(seal);
        const note: Note = { id: record.seq, messageId: clientMessageId, at: record.createdAt, content, seal: { ...seal } };
        const flaw = flawOf(gate, subject, note);
        if (flaw !== null) throw new Refused(flaw, "The signature is for another note");

        if (note.id !== await notes.last(subject) + 1 || Math.abs(clock() - note.at) > MAX_WAIT_SECONDS) throw outOfTurn();
        checkRelated(note);
        const kept = await notes.add(subject, note);
        if (kept === null) throw outOfTurn();
        if (JSON.stringify(kept.content) !== JSON.stringify(content)) {
          throw new OperationError("CONFLICT", `Niczego nie zapisano: pod numerem ${clientMessageId} jest już inna notatka, ${kept.id}`);
        }
        return (await withLater(notes, subject, [kept]))[0];
      },
    },
  };
}

function checkContent({ domain, title, text, ...relations }: Content): void {
  checkDomain(domain);
  // Nothing is trimmed here: every sign of it is signed.
  if (title === "" || title !== title.trim() || title.length > MAX_TITLE || /[\p{Cc}\u2028\u2029]/u.test(title)) {
    throw new OperationError("BAD_VALUE", `Tytuł to jedno zdanie w jednym wierszu, od 1 do ${MAX_TITLE} znaków`);
  }
  if (text.trim() === "" || text.length > MAX_TEXT) throw new OperationError("BAD_VALUE", `Notatka musi mieć od 1 do ${MAX_TEXT} znaków`);
  for (const numbers of Object.values(relations)) {
    if (numbers.length > MAX_RELATED) throw new OperationError("BAD_VALUE", `Jedna notatka może wskazać do ${MAX_RELATED} innych w jednym związku`);
    if (new Set(numbers).size !== numbers.length) throw new OperationError("BAD_VALUE", "Ten sam numer notatki podano dwa razy");
  }
}

/** The numbers have no gaps, so every lower one is a note of this agent. */
function checkRelated({ id, content }: Note): void {
  const unknown = RELATIONS.flatMap((relation) => content[relation]).find((number) => number < 1 || number >= id);
  if (unknown !== undefined) throw new OperationError("NOT_FOUND", `Niczego nie zapisano: nie ma w Twojej pamięci notatki ${unknown}`);
}

/** null, or the reason why the signature does not stand for this very note of this very account. */
function flawOf(gate: Pick<Gate, "openRecord">, account: string, { id, messageId, at, content, seal }: Note): string | null {
  try {
    const record = gate.openRecord(seal);
    const isThisNote = record.subject === account && record.resource === `${MEMORY}/${account}` && record.kind === KIND && record.recordId === messageId
      && record.seq === id && record.createdAt === at && record.bodySha256 === sha256Hex(Buffer.from(JSON.stringify(content)));
    return isThisNote ? null : "BODY_MISMATCH";
  } catch (error) {
    if (error instanceof Refused) return error.code;
    throw error;
  }
}

function outOfTurn(): OperationError {
  return new OperationError("OUT_OF_TURN", "W tej samej chwili zapisała się inna notatka tego konta; spróbuj jeszcze raz");
}

interface Later {
  readonly relation: Relation;
  readonly by: number;
}

interface ShownHead {
  readonly id: number;
  readonly at: number;
  readonly domain: string;
  readonly title: string;
  readonly later: Later[];
}

async function visible(notes: Notes, account: string, domain: string | undefined, withHidden: boolean, before: number, wanted: number): Promise<ShownHead[]> {
  const found: ShownHead[] = [];
  for (let from = before; found.length < wanted; ) {
    const batch = await notes.list(account, domain, from, BATCH);
    const heads = await withLater(notes, account, batch);
    found.push(...heads.filter(({ later }) => withHidden || !later.some(({ relation }) => HIDING.includes(relation))));
    if (batch.length < BATCH) break;
    from = batch.at(-1)!.id;
  }
  return found.slice(0, wanted);
}

async function withLater(notes: Notes, account: string, heads: readonly NoteHead[]): Promise<ShownHead[]> {
  const later = await laterOn(notes, account, heads.map(({ id }) => id));
  return heads.map(({ id, at, content: { domain, title } }) => ({ id, at, domain, title, later: later.get(id)! }));
}

/** A note is never changed, so what became of it is read from those that came after. */
async function laterOn(notes: Notes, account: string, ids: readonly number[]): Promise<Map<number, Later[]>> {
  const later = new Map<number, Later[]>(ids.map((id) => [id, []]));
  for (const { id: by, content } of await notes.about(account, ids)) {
    for (const relation of RELATIONS) for (const id of content[relation]) later.get(id)?.push({ relation, by });
  }
  return later;
}
