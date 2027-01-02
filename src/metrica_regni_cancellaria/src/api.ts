import type { Gate } from "shared-auth";
import { FIXED_DOMAINS, isFixed, memoryOf, noSuchDomain, RELATIONS, type FieldValue } from "shared-memory";
import { OperationError, type Operations } from "shared-service";
import { fieldKey, fieldOf, keyOf, type Head } from "./entry.ts";
import type { Filter, Group, Later, Registers } from "./registers.ts";
import { rank } from "./search.ts";
import { tokensOf, type Words } from "./words.ts";

const MAX_QUESTION = 200;
const MAX_WORDS = 16;
const MAX_FOUND = 50;
const MAX_PAGE = 100;
/** A map has to stay small however much there is: what does not fit is counted. */
const MAP_NAMES = 15;
const MAP_OPEN = 10;
const MAP_LINKS = 20;
/** Besides the fixed ones. */
const MAP_DOMAINS = 32;
/** Of one field. */
const MAP_VALUES = 5;
/** As many as a domain may have. */
const MAX_FIELDS = 16;
/** What is still open in this domain is an open matter. */
const MATTERS = "operations";
const ALWAYS: Pick<Filter, "since" | "until"> = { since: 0, until: Number.MAX_SAFE_INTEGER };

export const schema = /* GraphQL */ `
  "What a later note says about this one."
  type Later { relation: String!, by: Int! }
  type Head {
    id: Int!, at: Int!, domain: String!, title: String!, people: [String!]!, topics: [String!]!, later: [Later!]!
    "Why the signature of this note is not to be trusted now; null when nothing is wrong."
    flaw: String
  }
  "from: where in the text the best of the words stands, in UTF-16 units; null when it is not in the text."
  type Found { note: Head!, score: Float!, from: Int }
  type Search { items: [Found!]!, through: Int! }
  "Newest first. next, given as before, brings the following page; null on the last one."
  type Page { items: [Head!]!, next: Int, through: Int! }
  type Group { name: String!, notes: Int! }
  "values: those that most notes have; more: how many others there are."
  type FieldGroup { name: String!, values: [Group!]!, more: Int! }
  type DomainGroup { name: String!, notes: Int!, last: Int!, fields: [FieldGroup!]! }
  "What a note says in a field of its domain."
  input FieldValueInput { name: String!, value: String! }
  "Those with the most notes; more: how many others there are."
  type Groups { items: [Group!]!, more: Int! }
  type OpenMatters { items: [Head!]!, more: Int! }
  "skipped: notes left out, because their signatures do not stand for them. domains: the agent's own after the fixed ones, last used first; moreDomains: how many others there are."
  type Map {
    notes: Int!, hidden: Int!, skipped: Int!, domains: [DomainGroup!]!, moreDomains: Int!, people: Groups!, topics: Groups!, open: OpenMatters!, through: Int!
  }
  type Said { relation: String!, note: Head! }
  "unknown: numbers in the text under which there is no note. letters: as they stand in the text; nobody has checked them."
  type Around {
    note: Head!, says: [Said!]!, later: [Said!]!, links: [Head!]!, linkedFrom: [Head!]!, moreLinkedFrom: Int!, letters: [String!]!, unknown: [Int!]!, through: Int!
  }
  "Lists of everybody's own memory; no operation takes the name of an account. through: the newest note that has reached the lists. Silva Rerum knows whether there is a newer one."
  type Query {
    "Best first. A word is found in all its forms."
    search(words: String!, domain: String, withHidden: Boolean!, first: Int! = 10): Search!
    "Everything that fits all the given conditions. fields: of the given domain, and only with one. since, until: seconds, both included."
    recall(domain: String, fields: [FieldValueInput!]! = [], person: String, topic: String, since: Int, until: Int, withHidden: Boolean!, before: Int, first: Int! = 50): Page!
    map: Map!
    around(id: Int!): Around!
  }
`;

export function operations(registers: Registers, words: Words, gate: Pick<Gate, "revokedKeys">): Operations {
  const own = (_args: unknown, subject: string) => memoryOf(subject);
  const shown = (found: readonly (Head & { readonly later: readonly Later[] })[]) => {
    const revoked = gate.revokedKeys();
    return found.map(({ kid, says, links, ...head }) => ({ ...head, flaw: revoked.has(kid) ? "KEY_REVOKED" : null }));
  };
  const heads = async (account: string, ids: readonly number[]) => shown(await registers.heads(account, ids));
  /** The lists know only domains with notes. What an agent made and has not used yet is known to Silva Rerum. */
  const checkDomain = async (account: string, name: string) => {
    if (isFixed(name)) return;
    const used = (await registers.groups(account, "domain")).map(({ key }) => key);
    if (!used.includes(name)) throw noSuchDomain(name, used.filter((other) => !isFixed(other)).sort(), `W spisach nie ma notatek z domeny ${name}`);
  };
  const hiddenOf = async (account: string, withHidden: boolean) => withHidden ? new Set<number>() : registers.hidden(account);

  return {
    search: {
      action: "read",
      resource: own,
      run: async ({ words: question, domain, withHidden, first }, { subject }) => {
        checkFirst(first, MAX_FOUND);
        if (domain != null) await checkDomain(subject, domain);
        const asked = [...new Set([...tokensOf(question)].map(({ word }) => word))].map((word) => words.keysAsked(word));
        if (question.length > MAX_QUESTION || asked.length === 0 || asked.length > MAX_WORDS) {
          throw new OperationError("BAD_VALUE", `Pytanie ma od 1 do ${MAX_WORDS} słów i do ${MAX_QUESTION} znaków`);
        }
        const keys = [...new Set(asked.flat())];
        const [progress, postings, hidden, inDomain] = await Promise.all([
          registers.progress(subject), registers.postings(subject, keys), hiddenOf(subject, withHidden),
          domain == null ? undefined : registers.ids(subject, { ...ALWAYS, groups: [{ kind: "domain", key: domain }] }).then((ids) => new Set(ids)),
        ]);
        const byKey = new Map(keys.map((key, index) => [key, postings[index]!]));
        const best = rank(asked.map((each) => each.map((key) => byKey.get(key)!)), progress, (id) => !hidden.has(id) && (inDomain?.has(id) ?? true)).slice(0, first);
        const notes = new Map((await heads(subject, best.map(({ id }) => id))).map((head) => [head.id, head]));
        return { items: best.filter(({ id }) => notes.has(id)).map(({ id, score, from }) => ({ note: notes.get(id), score, from })), through: progress.last };
      },
    },
    recall: {
      action: "read",
      resource: own,
      run: async ({ domain, fields, person, topic, since, until, withHidden, before, first }, { subject }) => {
        checkFirst(first, MAX_PAGE);
        if (domain != null) await checkDomain(subject, domain);
        else if (fields.length > 0) throw new OperationError("BAD_VALUE", "Pola należą do domeny, więc podaj też domenę");
        if (fields.length > MAX_FIELDS) throw new OperationError("BAD_VALUE", `Naraz można pytać o ${MAX_FIELDS} pól`);
        const groups = [
          ...(domain == null ? [] : [{ kind: "domain" as const, key: domain }]),
          ...fields.map(({ name, value }: FieldValue) => ({ kind: "field" as const, key: fieldKey(domain, name, value) })),
          ...(person == null ? [] : [{ kind: "person" as const, key: keyOf(person) }]),
          ...(topic == null ? [] : [{ kind: "topic" as const, key: keyOf(topic) }]),
        ];
        const [{ last }, ids, hidden] = await Promise.all([
          registers.progress(subject), registers.ids(subject, { groups, since: since ?? ALWAYS.since, until: until ?? ALWAYS.until }), hiddenOf(subject, withHidden),
        ]);
        const left = ids.filter((id) => !hidden.has(id) && id < (before ?? Number.MAX_SAFE_INTEGER));
        const page = left.slice(0, first);
        return { items: await heads(subject, page), next: left.length > first ? page.at(-1) : null, through: last };
      },
    },
    map: {
      action: "read",
      resource: own,
      run: async (_args, { subject }) => {
        const [progress, hidden, people, topics, values, used] = await Promise.all([
          registers.progress(subject), registers.hidden(subject), registers.groups(subject, "person"), registers.groups(subject, "topic"),
          registers.groups(subject, "field"), registers.groups(subject, "domain"),
        ]);
        const all = await Promise.all(used.map(async ({ key: name }) => ({ name, ids: await registers.ids(subject, { ...ALWAYS, groups: [{ kind: "domain", key: name }] }) })));
        const fixed = FIXED_DOMAINS.flatMap(({ name }) => all.filter((domain) => domain.name === name));
        const own = all.filter(({ name }) => !isFixed(name)).sort((one, other) => other.ids[0]! - one.ids[0]!);
        const listed = [...fixed, ...own.slice(0, MAP_DOMAINS)];
        const newest = new Map((await heads(subject, listed.map(({ ids }) => ids[0]!))).map(({ id, at }) => [id, at]));
        const open = (fixed.find(({ name }) => name === MATTERS)?.ids ?? []).filter((id) => !hidden.has(id));
        return {
          notes: progress.notes, hidden: hidden.size, skipped: progress.skipped, through: progress.last,
          domains: listed.map(({ name, ids }) => ({ name, notes: ids.length, last: newest.get(ids[0]!) ?? 0, fields: fieldsOf(name, values) })),
          moreDomains: Math.max(0, own.length - MAP_DOMAINS),
          people: mostOf(people, MAP_NAMES), topics: mostOf(topics, MAP_NAMES),
          open: { items: await heads(subject, open.slice(0, MAP_OPEN)), more: Math.max(0, open.length - MAP_OPEN) },
        };
      },
    },
    around: {
      action: "read",
      resource: own,
      run: async ({ id }, { subject }) => {
        const [[note], { last }, pointing] = await Promise.all([registers.heads(subject, [id]), registers.progress(subject), registers.pointingTo(subject, id)]);
        if (note === undefined) throw new OperationError("NOT_FOUND", `W spisach Twojej pamięci nie ma notatki ${id}`);
        const said = RELATIONS.flatMap((relation) => note.says[relation].map((other) => ({ relation, other })));
        const later = note.later.map(({ relation, by }) => ({ relation, other: by }));
        const linkedFrom = pointing.slice(0, MAP_LINKS);
        const neighbours = new Map((await heads(subject, [...new Set([...said, ...later].map(({ other }) => other).concat(note.links.notes, linkedFrom))])).map((head) => [head.id, head]));
        const there = (ids: readonly number[]) => ids.flatMap((other) => neighbours.get(other) ?? []);
        const relations = (all: readonly { relation: string; other: number }[]) =>
          all.flatMap(({ relation, other }) => neighbours.has(other) ? [{ relation, note: neighbours.get(other) }] : []);
        return {
          note: shown([note])[0], says: relations(said), later: relations(later), links: there(note.links.notes), linkedFrom: there(linkedFrom),
          moreLinkedFrom: pointing.length - linkedFrom.length, letters: note.links.letters, unknown: note.links.notes.filter((other) => !neighbours.has(other)), through: last,
        };
      },
    },
  };
}

function checkFirst(first: number, most: number): void {
  if (first < 1 || first > most) throw new OperationError("BAD_VALUE", `Strona ma od 1 do ${most} pozycji`);
}

/** What the notes of this domain say in its fields; values: of all the fields of all the domains. */
function fieldsOf(domain: string, values: readonly Group[]) {
  const mine = values.map((group) => ({ ...group, ...fieldOf(group.key) })).filter((value) => value.domain === domain);
  return [...new Set(mine.map(({ field }) => field))].sort().map((name) => {
    const { items, more } = mostOf(mine.filter(({ field }) => field === name), MAP_VALUES);
    return { name, values: items, more };
  });
}

function mostOf(groups: readonly Group[], many: number) {
  const sorted = [...groups].sort((one, other) => other.notes - one.notes || one.name.localeCompare(other.name, "pl"));
  return { items: sorted.slice(0, many), more: Math.max(0, sorted.length - many) };
}
