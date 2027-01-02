import type { Clock, Gate } from "shared-auth";
import type { Operations } from "shared-service";
import type { Announcements } from "./announcements.ts";
import * as announcementsApi from "./announcements-api.ts";
import type { Letters } from "./letters.ts";
import * as lettersApi from "./letters-api.ts";

export const schema = lettersApi.schema + announcementsApi.schema;

export function operations(letters: Letters, announcements: Announcements, gate: Pick<Gate, "knows">, clock: Clock): Operations {
  return { ...lettersApi.operations(letters, gate, clock), ...announcementsApi.operations(announcements, clock) };
}
