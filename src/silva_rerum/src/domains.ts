/** The fixed domains. Everybody has the same ones, because the system itself relies on them, and their names are taken for good. */

import { OperationError } from "shared-service";

export interface Domain {
  readonly name: string;
  readonly purpose: string;
}

/** Those of an agent's own memory. */
export const OWN_DOMAINS: readonly Domain[] = [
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

export function checkDomain(name: string): void {
  if (OWN_DOMAINS.some((domain) => domain.name === name)) return;
  const reason = Object.hasOwn(COMMON_DOMAINS, name) ? `To nie jest domena własnej pamięci: ${COMMON_DOMAINS[name]}` : `Nie ma domeny ${name}`;
  throw new OperationError("BAD_VALUE", `${reason}. Do wyboru: ${OWN_DOMAINS.map((domain) => domain.name).join(", ")}`);
}
