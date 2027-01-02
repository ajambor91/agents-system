/** What an agent does with the domains of its memory, and what they want of its notes. */

import type { Clock, Gate } from "shared-auth";
import {
  descriptionOf, FIXED_DOMAINS, flawOf, isFixed, isName, memoryOf, noSuchDomain, whyCommon, type DescribedDomain, type Description, type Domain, type Field, type FieldValue,
} from "shared-memory";
import { OperationError, type Operations } from "shared-service";
import type { Domains } from "./domains.ts";
import { enter, isLine, isSame, nextTurn, signedEntry } from "./entering.ts";
import type { Notes } from "./notes.ts";

/** All of them are read at the beginning of a session, so there cannot be many. */
const MAX_OPEN = 32;
const MAX_PURPOSE = 160;
const MAX_FIELDS = 16;
const MAX_OPTIONS = 16;
const MAX_VALUE = 64;
const MAX_VERSIONS = 20;

export const domainTypes = /* GraphQL */ `
  "values: the only ones allowed; none: any."
  type Field { name: String!, isRequired: Boolean!, values: [String!]! }
  input FieldInput { name: String!, isRequired: Boolean!, values: [String!]! }
  type DomainVersion {
    id: Int!, at: Int!, purpose: String!, fields: [Field!]!, isOpen: Boolean!
    "Why the signature does not hold for this version as it lies here now; null when it holds."
    flaw: String
  }
  "isOwn: made by the agent; the others are the same for everybody. flaw: of its newest version."
  type Domain { name: String!, purpose: String!, fields: [Field!]!, isOpen: Boolean!, isOwn: Boolean!, notes: Int!, flaw: String }
  "versions: newest first, without the oldest ones when there are very many; none when the domain is not the agent's own."
  type DomainHistory { domain: Domain!, versions: [DomainVersion!]! }
  "last: the number of the newest note. missing: how many numbers below it have no note; missingVersions: the same for the descriptions of domains."
  type Memory { domains: [Domain!]!, last: Int!, missing: Int!, missingVersions: Int! }
  "current: what the domain is now; null when there is none of this name."
  type DomainTurn { id: Int!, at: Int!, current: DomainVersion }
  type NamedDomain { name: String!, purpose: String!, isOpen: Boolean! }
  "previous: what the domain was before; null when it is new, and the same as version when nothing has changed. similar: for a new one, others with a name much like it."
  type Described { version: DomainVersion!, previous: DomainVersion, similar: [NamedDomain!]! }
`;

export const domainQueries = /* GraphQL */ `
    memory: Memory!
    domain(name: String!): DomainHistory!
    "The number and the time that the next description has to be signed with."
    nextVersion(name: String!): DomainTurn!
`;

export const domainMutations = /* GraphQL */ `
    "Makes a domain, changes it, closes it or opens it again. seal: a record with what nextVersion gave, over JSON.stringify of { name, purpose, fields: [{ name, isRequired, values }], isOpen }."
    describe(name: String!, purpose: String!, fields: [FieldInput!]!, isOpen: Boolean!, clientMessageId: ID!, seal: Seal!): Described!
`;

export function domainOperations(notes: Notes, domains: Domains, gate: Pick<Gate, "openRecord">, clock: Clock): Operations {
  const own = (_args: unknown, subject: string) => memoryOf(subject);
  const shown = (account: string, version: DescribedDomain) => {
    const { name, ...content } = version.content;
    return { ...content, id: version.id, at: version.at, flaw: flawOf(gate, account, "domain", version) };
  };
  const ownDomain = (account: string, version: DescribedDomain, many: number) => ({ ...version.content, isOwn: true, notes: many, flaw: flawOf(gate, account, "domain", version) });
  const fixedDomain = (domain: Domain, many: number) => ({ ...domain, fields: [], isOpen: true, isOwn: false, notes: many, flaw: null });
  return {
    memory: {
      action: "read",
      resource: own,
      run: async (_args, { subject }) => {
        const [counts, mine, last] = await Promise.all([notes.count(subject), domains.current(subject), notes.last(subject)]);
        const many = new Map(counts.map((count) => [count.domain, count.notes]));
        return {
          domains: [
            ...FIXED_DOMAINS.map((domain) => fixedDomain(domain, many.get(domain.name) ?? 0)),
            ...mine.map(({ newest }) => ownDomain(subject, newest, many.get(newest.content.name) ?? 0)),
          ],
          last,
          missing: Math.max(0, ...counts.map((count) => count.last)) - counts.reduce((sum, count) => sum + count.notes, 0),
          missingVersions: Math.max(0, ...mine.map(({ newest }) => newest.id)) - mine.reduce((sum, { versions }) => sum + versions, 0),
        };
      },
    },
    domain: {
      action: "read",
      resource: own,
      run: async ({ name }, { subject }) => {
        const [versions, counts] = await Promise.all([domains.versions(subject, name, MAX_VERSIONS), notes.count(subject)]);
        const many = counts.find(({ domain }) => domain === name)?.notes ?? 0;
        const fixed = FIXED_DOMAINS.find((domain) => domain.name === name);
        if (fixed !== undefined) return { domain: fixedDomain(fixed, many), versions: [] };
        if (versions[0] === undefined) throw await unknown(domains, subject, name);
        return { domain: ownDomain(subject, versions[0], many), versions: versions.map((version) => shown(subject, version)) };
      },
    },
    nextVersion: {
      action: "read",
      resource: own,
      run: async ({ name }, { subject }) => {
        checkOwnName(name);
        const [[current], turn] = await Promise.all([domains.versions(subject, name, 1), nextTurn(domains, subject, clock)]);
        return { ...turn, current: current === undefined ? null : shown(subject, current) };
      },
    },
    describe: {
      action: "append",
      resource: own,
      run: async ({ clientMessageId, seal, ...fields }, { subject }) => {
        const content = descriptionOf(fields);
        checkDescription(content);
        const version = await signedEntry({ gate, clock, book: domains }, subject, "domain", content, { clientMessageId, seal });
        const all = (await domains.current(subject)).map(({ newest }) => newest);
        const before = all.find((other) => other.content.name === content.name);
        // Sent again, or wished for something that is so already: one version is enough, unless its signature is worth nothing by now.
        if (before !== undefined && isSame(before.content, content) && flawOf(gate, subject, "domain", before) === null) return { version: shown(subject, before), previous: shown(subject, before), similar: [] };
        if (before === undefined && !content.isOpen) throw await unknown(domains, subject, content.name);
        if (content.isOpen && !before?.content.isOpen && all.filter((other) => other.content.isOpen).length >= MAX_OPEN) {
          throw new OperationError("BAD_VALUE", `Otwartych domen własnych może być do ${MAX_OPEN}; najpierw zamknij którąś`);
        }
        const kept = await enter(domains, subject, version);
        if (kept.id !== version.id) throw new OperationError("CONFLICT", `Niczego nie zmieniono: ten opis zapisano już jako ${kept.id}, a potem domena się zmieniła`);
        const others = [...FIXED_DOMAINS.map((domain) => ({ ...domain, isOpen: true })), ...all.map((other) => other.content)];
        return {
          version: shown(subject, kept),
          previous: before === undefined ? null : shown(subject, before),
          similar: before === undefined ? others.filter((other) => isSimilar(other.name, content.name)).map(({ name, purpose, isOpen }) => ({ name, purpose, isOpen })) : [],
        };
      },
    },
  };
}

/** For reading: a closed domain will do. */
export async function checkDomain(domains: Domains, account: string, name: string): Promise<void> {
  if (!isFixed(name) && (await domains.versions(account, name, 1)).length === 0) throw await unknown(domains, account, name);
}

/** For a new note: the domain is open and the fields are such as it wants. */
export async function checkPlace(domains: Domains, account: string, name: string, values: readonly FieldValue[]): Promise<void> {
  const [version] = isFixed(name) ? [] : await domains.versions(account, name, 1);
  if (version === undefined && !isFixed(name)) throw await unknown(domains, account, name);
  if (version?.content.isOpen === false) throw new OperationError("BAD_VALUE", `Domena ${name} jest zamknięta; otwórz ją na nowo albo wybierz inną`);
  checkFields(name, version?.content.fields ?? [], values);
}

function checkFields(domain: string, fields: readonly Field[], values: readonly FieldValue[]): void {
  const refused = (why: string) => {
    const wanted = fields.map(({ name, isRequired, values: options }) => `${name}${isRequired ? " (obowiązkowe)" : ""}${options.length > 0 ? `: ${options.join(", ")}` : ""}`);
    return new OperationError("BAD_VALUE", `${why}. ${wanted.length > 0 ? `Pola domeny ${domain}: ${wanted.join("; ")}` : `Domena ${domain} nie ma własnych pól`}`);
  };
  for (const { name, value } of values) {
    const field = fields.find((one) => one.name === name);
    if (field === undefined) throw refused(`Nie ma pola ${name}`);
    if (values.filter((one) => one.name === name).length > 1) throw refused(`Pole ${name} podano dwa razy`);
    if (field.values.length > 0 ? !field.values.includes(value) : !isLine(value, MAX_VALUE)) {
      throw refused(field.values.length > 0 ? `Pole ${name} nie przyjmuje takiej wartości` : `Wartość pola ${name} ma od 1 do ${MAX_VALUE} znaków w jednym wierszu`);
    }
  }
  const missing = fields.find(({ name, isRequired }) => isRequired && !values.some((one) => one.name === name));
  if (missing !== undefined) throw refused(`Brakuje pola ${missing.name}`);
}

function checkDescription({ name, purpose, fields }: Description): void {
  checkOwnName(name);
  if (!isLine(purpose, MAX_PURPOSE)) throw new OperationError("BAD_VALUE", `Opis domeny to jedno zdanie w jednym wierszu, od 1 do ${MAX_PURPOSE} znaków`);
  if (fields.length > MAX_FIELDS) throw new OperationError("BAD_VALUE", `Domena może mieć do ${MAX_FIELDS} pól`);
  for (const field of fields) {
    checkName(field.name, "pola");
    if (fields.filter((other) => other.name === field.name).length > 1) throw new OperationError("BAD_VALUE", `Pole ${field.name} podano dwa razy`);
    // The lists do not tell capital letters from small ones.
    const isDistinct = new Set(field.values.map((value) => value.toLowerCase())).size === field.values.length;
    if (field.values.length > MAX_OPTIONS || !isDistinct || !field.values.every((value) => isLine(value, MAX_VALUE))) {
      throw new OperationError("BAD_VALUE", `Pole ${field.name} może mieć do ${MAX_OPTIONS} różnych wartości do wyboru, każda od 1 do ${MAX_VALUE} znaków w jednym wierszu`);
    }
  }
}

function checkOwnName(name: string): void {
  if (isFixed(name)) throw new OperationError("BAD_VALUE", `Domena ${name} jest stała i taka sama u wszystkich; nie da się jej zmienić ani zamknąć`);
  const common = whyCommon(name);
  if (common !== null) throw new OperationError("BAD_VALUE", common);
  checkName(name, "domeny");
}

function checkName(name: string, whose: string): void {
  if (!isName(name)) {
    throw new OperationError("BAD_VALUE", `Nazwa ${whose} ma od 2 do 32 znaków: małe litery bez ogonków, cyfry i myślniki, a na początku literę`);
  }
}

async function unknown(domains: Domains, account: string, name: string): Promise<OperationError> {
  return noSuchDomain(name, (await domains.current(account)).filter(({ newest }) => newest.content.isOpen).map(({ newest }) => newest.content.name));
}

/** Two sessions easily make two domains for one thing. Only a warning comes of it, so a guess is enough. */
function isSimilar(one: string, other: string): boolean {
  const shorter = Math.min(one.length, other.length);
  const beginning = Math.min(5, shorter);
  return (shorter >= 4 && one.slice(0, beginning) === other.slice(0, beginning)) || distance(one, other) <= (shorter < 6 ? 1 : 2);
}

/** How many signs have to be changed, added or left out to make one of the other. */
function distance(one: string, other: string): number {
  let row = Array.from({ length: other.length + 1 }, (_, index) => index);
  for (let i = 1; i <= one.length; i += 1) {
    const next = [i];
    for (let j = 1; j <= other.length; j += 1) next[j] = Math.min(row[j]! + 1, next[j - 1]! + 1, row[j - 1]! + (one[i - 1] === other[j - 1] ? 0 : 1));
    row = next;
  }
  return row[other.length]!;
}
