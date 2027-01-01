/** Rooms of the forum, as the data office's catalogue names them. */

import { SUBJECT } from "./consts.ts";
import { ConfigurationInvalid } from "./errors.ts";
import { hasExactly, isOneOf, isText, matches } from "./values.ts";

/** market/…: open to whoever may use the markets; room/…: only for those who were given a right to it. */
export const ROOM_KINDS: readonly string[] = ["market", "room"];
export const ROOM_STATES: readonly string[] = ["open", "closed"];
export const MAX_RETENTION_HOURS = 72;
export const MAX_PURPOSE = 200;
const PLACE = new RegExp(`^(${ROOM_KINDS.join("|")})/[a-z0-9][a-z0-9_-]{0,63}$`);

export interface Room {
  /** Its address, and under data/ its resource: market/rynek. */
  readonly place: string;
  /** One sentence for whoever comes in. */
  readonly purpose: string;
  /** How long what is said there can be read. */
  readonly retentionHours: number;
  /** In a closed one nobody writes any more. */
  readonly state: "open" | "closed";
  readonly openedBy: string;
}

export function isPlace(value: unknown): value is string {
  return matches(PLACE, value);
}

export function parseRoom(entry: unknown): Room {
  if (!hasExactly(entry, ["place", "purpose", "retentionHours", "state", "openedBy"])) {
    throw new ConfigurationInvalid("A room needs exactly: place, purpose, retentionHours, state, openedBy");
  }
  const { place, purpose, retentionHours, state, openedBy } = entry;
  if (!isPlace(place)) throw new ConfigurationInvalid("Room: wrong place");
  if (!isText(purpose) || purpose.length > MAX_PURPOSE) throw new ConfigurationInvalid("Room: wrong purpose");
  if (!Number.isInteger(retentionHours) || (retentionHours as number) < 1 || (retentionHours as number) > MAX_RETENTION_HOURS) {
    throw new ConfigurationInvalid("Room: wrong retentionHours");
  }
  if (!isOneOf(ROOM_STATES, state)) throw new ConfigurationInvalid("Room: wrong state");
  if (!matches(SUBJECT, openedBy)) throw new ConfigurationInvalid("Room: wrong openedBy");
  return { place, purpose, retentionHours: retentionHours as number, state: state as Room["state"], openedBy };
}
