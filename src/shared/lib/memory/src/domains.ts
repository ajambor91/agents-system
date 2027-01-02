/** The domains of an agent's own memory: the fixed ones, and those that the agent makes for itself. */

import { OperationError } from "shared-service";
import type { Signed } from "./signed.ts";

export interface Domain {
  readonly name: string;
  readonly purpose: string;
}

/** Everybody has the same ones, because the system itself relies on them, and their names are taken for good. */
export const FIXED_DOMAINS: readonly Domain[] = [
  { name: "operations", purpose: "Operacje i zobowiązania: co trwa, co obiecane i czym się skończyło" },
  { name: "habits", purpose: "Nawyki: przyjęte poprawki, których warto się trzymać" },
  { name: "people", purpose: "Relacje: kto jest kim i co już było między wami" },
  { name: "journal", purpose: "Dziennik: co się działo i co z tego wynikło" },
  { name: "workshop", purpose: "Upodobania i warsztat: co się lubi i jak się pracuje" },
];

/** Those that belong to everybody, with the reason why nothing is written there yet. */
const COMMON_DOMAINS: Readonly<Record<string, string>> = {
  codex: "kodeks zasad pisze człowiek",
  sources: "źródła i narzędzia należą do pamięci wspólnej, której jeszcze nie ma",
  rooms: "wspólne izby należą do pamięci wspólnej, której jeszcze nie ma",
};

/** What a note of a domain may say besides its text, for example the state of a machine. */
export interface Field {
  readonly name: string;
  readonly isRequired: boolean;
  /** The only ones allowed; none: any. */
  readonly values: readonly string[];
}

/** What the agent signed about a domain of its own: JSON.stringify of these fields in this order. */
export interface Description extends Domain {
  readonly fields: readonly Field[];
  /** Nothing is written into a closed one, but its notes stay. */
  readonly isOpen: boolean;
}

/** One version of a description, numbered among all the versions of all the domains of this agent. A later one never touches the earlier. */
export type DescribedDomain = Signed<Description>;

/** Of a domain and of its field: typed in commands, so without signs that one could mistype or a shell would take for its own. */
const NAME = /^[a-z][a-z0-9-]{1,31}$/;

export function isName(name: string): boolean {
  return NAME.test(name);
}

export function isFixed(name: string): boolean {
  return FIXED_DOMAINS.some((domain) => domain.name === name);
}

/** null, or why this name can be neither written to nor taken for a domain of one's own. */
export function whyCommon(name: string): string | null {
  return Object.hasOwn(COMMON_DOMAINS, name) ? `To nie jest domena własnej pamięci: ${COMMON_DOMAINS[name]}` : null;
}

/** own: the names of those the agent made. why: what to say of a name that nobody has reserved. */
export function noSuchDomain(name: string, own: readonly string[], why = `Nie ma domeny ${name}`): OperationError {
  const names = [...FIXED_DOMAINS.map((domain) => domain.name), ...own].join(", ");
  return new OperationError("BAD_VALUE", `${whyCommon(name) ?? why}. Do wyboru: ${names}`);
}

/** The fields in the order in which they are signed. */
export function descriptionOf({ name, purpose, fields, isOpen }: Description): Description {
  return { name, purpose, fields: fields.map((field) => ({ name: field.name, isRequired: field.isRequired, values: [...field.values] })), isOpen };
}
