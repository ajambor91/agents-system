import type { Clock, Gate } from "shared-auth";
import { contentOf, flawOf, HIDING, linksIn, memoryOf, RELATIONS, type Content, type Note, type Relation } from "shared-memory";
import { OperationError, type Operations } from "shared-service";
import { checkDomain, checkPlace, domainMutations, domainOperations, domainQueries, domainTypes } from "./domains-api.ts";
import type { Domains } from "./domains.ts";
import { enter, isLine, nextTurn, signedEntry } from "./entering.ts";
import type { Lister } from "./lister.ts";
import type { NoteHead, Notes } from "./notes.ts";

const MAX_TITLE = 160;
const MAX_TEXT = 100_000;
const MAX_RELATED = 64;
/** People, and topics. */
const MAX_LABELS = 16;
const MAX_LABEL = 64;
const MAX_PAGE = 100;
/** Notes looked through at once, while those that somebody replaced or closed are left out of a page. */
const BATCH = 200;
/** A piece of a text shown with a found note: so much before the word that was found, and so much in all. */
const BEFORE_FOUND = 60;
const MAX_EXCERPT = 180;
const MAX_EXCERPTS = 50;

export const schema = /* GraphQL */ `
  "What a later note says about this one."
  type Later { relation: String!, by: Int! }
  type NoteHead { id: Int!, at: Int!, domain: String!, title: String!, later: [Later!]! }
  "Newest first. next, given as before, brings the following page; null on the last one."
  type NotePage { items: [NoteHead!]!, next: Int }
  type Note {
    id: Int!, at: Int!, domain: String!, title: String!, text: String!, people: [String!]!, topics: [String!]!, fields: [FieldValue!]!
    corrects: [Int!]!, replaces: [Int!]!, disputes: [Int!]!, closes: [Int!]!, later: [Later!]!
    "Why the signature does not hold for this note as it lies here now; null when it holds."
    flaw: String
  }
  type Turn { id: Int!, at: Int! }
  """
  listed: whether the lists of Metrica Regni have it already; when not, it gets there by itself.
  unknownLinks: numbers after #note: in the text under which there is no earlier note.
  """
  type Kept { note: NoteHead!, listed: Boolean!, unknownLinks: [Int!]! }
  "from: where in the text something was found, in UTF-16 units; null gives the beginning."
  input Place { id: Int!, from: Int }
  type Excerpt { id: Int!, text: String!, flaw: String }
  "last: the number of the newest note."
  type Excerpts { items: [Excerpt!]!, last: Int! }
  "What a note says in a field of its domain."
  type FieldValue { name: String!, value: String! }
  input FieldValueInput { name: String!, value: String! }
  ${domainTypes}
  input Seal { kid: String!, payload: String!, signature: String! }
  "Everybody's own memory. No operation takes the name of an account, so none reaches the memory of another."
  type Query {
    "The number and the time that the next note has to be signed with."
    nextNote: Turn!
    note(id: Int!): Note!
    "Without those replaced or closed, unless withHidden."
    notes(domain: String, withHidden: Boolean!, before: Int, first: Int! = 50): NotePage!
    "Pieces of texts, without those notes that are not there."
    excerpts(places: [Place!]!): Excerpts!
    ${domainQueries}
  }
  type Mutation {
    "seal: a record with what nextNote gave, over JSON.stringify of { domain, title, text, people, topics, fields: [{ name, value }], corrects, replaces, disputes, closes }. OUT_OF_TURN: ask nextNote again. Under a clientMessageId already used the first note comes back, or CONFLICT when this one says something else."
    remember(
      domain: String!, title: String!, text: String!, people: [String!]!, topics: [String!]!, fields: [FieldValueInput!]!
      corrects: [Int!]!, replaces: [Int!]!, disputes: [Int!]!, closes: [Int!]!
      clientMessageId: ID!, seal: Seal!
    ): Kept!
    ${domainMutations}
  }
`;

export function operations(notes: Notes, domains: Domains, lister: Pick<Lister, "list">, gate: Pick<Gate, "openRecord">, clock: Clock): Operations {
  const own = (_args: unknown, subject: string) => memoryOf(subject);
  return {
    ...domainOperations(notes, domains, gate, clock),
    nextNote: { action: "read", resource: own, run: (_args, { subject }) => nextTurn(notes, subject, clock) },
    note: {
      action: "read",
      resource: own,
      run: async ({ id }, { subject }) => {
        const note = await notes.find(subject, id);
        if (note === null) throw new OperationError("NOT_FOUND", `Nie ma w Twojej pamięci notatki ${id}`);
        return { ...note.content, id, at: note.at, later: (await laterOn(notes, subject, [id])).get(id), flaw: flawOf(gate, subject, "note", note) };
      },
    },
    notes: {
      action: "read",
      resource: own,
      run: async ({ domain, withHidden, before, first }, { subject }) => {
        if (first < 1 || first > MAX_PAGE) throw new OperationError("BAD_VALUE", `Strona ma od 1 do ${MAX_PAGE} pozycji`);
        if (domain != null) await checkDomain(domains, subject, domain);
        // One more than asked for tells whether any older one is left.
        const found = await visible(notes, subject, domain ?? undefined, withHidden, before ?? Number.MAX_SAFE_INTEGER, first + 1);
        return { items: found.slice(0, first), next: found.length > first ? found[first - 1]!.id : null };
      },
    },
    excerpts: {
      action: "read",
      resource: own,
      run: async ({ places }, { subject }) => {
        if (places.length > MAX_EXCERPTS) throw new OperationError("BAD_VALUE", `Naraz można zajrzeć do ${MAX_EXCERPTS} notatek`);
        const [last, ...found] = await Promise.all([notes.last(subject), ...places.map(({ id }: { id: number }) => notes.find(subject, id))]);
        const items = (found as (Note | null)[]).flatMap((note, index) =>
          note === null ? [] : [{ id: note.id, text: excerptOf(note.content.text, places[index].from ?? 0), flaw: flawOf(gate, subject, "note", note) }]);
        return { items, last };
      },
    },
    remember: {
      action: "append",
      resource: own,
      run: async ({ clientMessageId, seal, ...fields }, { subject }) => {
        const content = contentOf(fields);
        checkContent(content);
        await checkPlace(domains, subject, content.domain, content.fields);
        const note = await signedEntry({ gate, clock, book: notes }, subject, "note", content, { clientMessageId, seal });
        checkRelated(note);
        const kept = await enter(notes, subject, note);
        const [[head], listed] = await Promise.all([withLater(notes, subject, [kept]), lister.list(subject)]);
        return { note: head, listed, unknownLinks: linksIn(content.text).notes.filter((id) => id >= kept.id) };
      },
    },
  };
}

function checkContent({ title, text, people, topics, ...content }: Content): void {
  if (!isLine(title, MAX_TITLE)) {
    throw new OperationError("BAD_VALUE", `Tytuł to jedno zdanie w jednym wierszu, od 1 do ${MAX_TITLE} znaków`);
  }
  if (text.trim() === "" || text.length > MAX_TEXT) throw new OperationError("BAD_VALUE", `Notatka musi mieć od 1 do ${MAX_TEXT} znaków`);
  for (const labels of [people, topics]) {
    if (labels.length > MAX_LABELS) throw new OperationError("BAD_VALUE", `Jedna notatka może mieć do ${MAX_LABELS} osób i tyle samo tematów`);
    if (!labels.every((label) => isLine(label, MAX_LABEL))) {
      throw new OperationError("BAD_VALUE", `Osoba i temat to krótkie nazwy, od 1 do ${MAX_LABEL} znaków w jednym wierszu`);
    }
  }
  for (const numbers of RELATIONS.map((relation) => content[relation])) {
    if (numbers.length > MAX_RELATED) throw new OperationError("BAD_VALUE", `Jedna notatka może wskazać do ${MAX_RELATED} innych w jednym związku`);
    if (new Set(numbers).size !== numbers.length) throw new OperationError("BAD_VALUE", "Ten sam numer notatki podano dwa razy");
  }
}

/** The numbers have no gaps, so every lower one is a note of this agent. */
function checkRelated({ id, content }: Note): void {
  const unknown = RELATIONS.flatMap((relation) => content[relation]).find((number) => number < 1 || number >= id);
  if (unknown !== undefined) throw new OperationError("NOT_FOUND", `Niczego nie zapisano: nie ma w Twojej pamięci notatki ${unknown}`);
}

/** In one line, from the beginning of a word to the end of one. */
function excerptOf(text: string, from: number): string {
  const earliest = Math.max(0, Math.min(from, text.length) - BEFORE_FOUND);
  const nextWord = earliest + text.slice(earliest).search(/\s|$/);
  const start = earliest === 0 || nextWord > from ? earliest : nextWord;
  const whole = text.slice(start, start + MAX_EXCERPT);
  const isCut = start + MAX_EXCERPT < text.length;
  const piece = (isCut && /\s/.test(whole.trim()) ? whole.replace(/\s\S*$/, "") : whole).replace(/\s+/g, " ").trim();
  // A cut may fall in the middle of a sign that takes two units.
  return `${start > 0 ? "…" : ""}${piece.replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, "")}${isCut ? "…" : ""}`;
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
