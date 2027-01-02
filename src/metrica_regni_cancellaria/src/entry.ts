/** What the lists take from one note: its head, and its words with the places where they stand. The text itself stays in Silva Rerum. */

import { HIDING, linksIn, RELATIONS, type Content, type Links, type Note, type Relation, type Relations } from "shared-memory";
import { tokensOf, type Words } from "./words.ts";

export interface Head {
  readonly id: number;
  readonly at: number;
  readonly domain: string;
  readonly title: string;
  readonly people: readonly string[];
  readonly topics: readonly string[];
  /** The key it was signed with. */
  readonly kid: string;
  readonly says: Relations;
  readonly links: Links;
}

/** One word in one note. */
export interface Posting {
  readonly id: number;
  /** How often it stands there; a word of the title, a person, a topic or a field counts as several. */
  readonly times: number;
  /** Where in the text it stands first; -1: not in the text. */
  readonly from: number;
  /** The length of the whole note, counted in the same way. */
  readonly length: number;
}

/** A group of the last kind is one value of one field of one domain. */
export type GroupKind = "domain" | "person" | "topic" | "field";

export interface Entry {
  readonly head: Head;
  readonly messageId: string;
  readonly words: ReadonlyMap<string, Omit<Posting, "id">>;
  readonly groups: readonly { readonly kind: GroupKind; readonly key: string; readonly shown: string }[];
  /** What it says of earlier notes, and which of them leave the lists. */
  readonly about: readonly { readonly id: number; readonly relation: Relation }[];
  readonly hides: readonly number[];
}

const IN_TITLE = 3;
const IN_LABELS = 2;

export function entryOf({ id, messageId, at, content, seal }: Note, words: Words): Entry {
  const { domain, title, people, topics, fields } = content;
  const says = Object.fromEntries(RELATIONS.map((relation) => [relation, content[relation]])) as unknown as Relations;
  const about = RELATIONS.flatMap((relation) => content[relation].map((earlier) => ({ id: earlier, relation })));
  return {
    head: { id, at, domain, title, people, topics, kid: seal.kid, says, links: linksIn(content.text) },
    messageId,
    words: wordsOf(content, words),
    groups: [
      { kind: "domain", key: domain, shown: domain },
      ...unique(people).map(([key, shown]) => ({ kind: "person" as const, key, shown })),
      ...unique(topics).map(([key, shown]) => ({ kind: "topic" as const, key, shown })),
      ...fields.map(({ name, value }) => ({ kind: "field" as const, key: fieldKey(domain, name, value), shown: value })),
    ],
    about,
    hides: [...new Set(about.filter(({ relation }) => HIDING.includes(relation)).map((one) => one.id))],
  };
}

/** One person, topic or value, however it was typed. */
export function keyOf(name: string): string {
  return name.normalize("NFC").trim().toLowerCase();
}

/** The names of domains and fields have neither of the two signs that part them here. */
export function fieldKey(domain: string, field: string, value: string): string {
  return `${domain}/${field}=${keyOf(value)}`;
}

/** What fieldKey was made of, without the value. */
export function fieldOf(key: string): { domain: string; field: string } {
  const [, domain, field] = /^([^/]+)\/([^=]+)=/.exec(key)!;
  return { domain: domain!, field: field! };
}

function unique(names: readonly string[]): [key: string, shown: string][] {
  return [...new Map(names.map((name) => [keyOf(name), name.trim()]))];
}

function wordsOf({ title, text, people, topics, fields }: Content, words: Words): Entry["words"] {
  const found = new Map<string, { times: number; from: number }>();
  let length = 0;
  const count = (source: string, weight: number, isText: boolean) => {
    for (const { word, from } of tokensOf(source)) {
      length += weight;
      for (const key of words.keysOf(word)) {
        const known = found.get(key);
        if (known === undefined) found.set(key, { times: weight, from: isText ? from : -1 });
        else known.times += weight;
      }
    }
  };
  // The text first: then the place of a word is where it stands there.
  count(text, 1, true);
  count(title, IN_TITLE, false);
  for (const label of [...people, ...topics, ...fields.map(({ value }) => value)]) count(label, IN_LABELS, false);
  return new Map([...found].map(([key, { times, from }]) => [key, { times, from, length }]));
}
