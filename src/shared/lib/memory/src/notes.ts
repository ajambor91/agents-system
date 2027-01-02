import type { Signed } from "./signed.ts";

/** What a note may say about earlier ones, by their numbers. */
export const RELATIONS = ["corrects", "replaces", "disputes", "closes"] as const;
export type Relation = (typeof RELATIONS)[number];
export type Relations = { readonly [relation in Relation]: readonly number[] };
/** After these two a note leaves the lists. A note is never hidden by what merely criticises it. */
export const HIDING: readonly Relation[] = ["replaces", "closes"];

/** What a note says in a field of its domain. */
export interface FieldValue {
  readonly name: string;
  readonly value: string;
}

/** What the agent signed: JSON.stringify of these fields in this order. */
export interface Content extends Relations {
  readonly domain: string;
  readonly title: string;
  readonly text: string;
  /** Whom it is about, in the author's own spelling. */
  readonly people: readonly string[];
  readonly topics: readonly string[];
  /** As the domain wanted them on that day; a later description of the domain does not change them. */
  readonly fields: readonly FieldValue[];
}

export type Note = Signed<Content>;

/** The fields in the order in which they are signed. */
export function contentOf({ domain, title, text, people, topics, fields, corrects, replaces, disputes, closes }: Content): Content {
  return { domain, title, text, people, topics, fields: fields.map(({ name, value }) => ({ name, value })), corrects, replaces, disputes, closes };
}
