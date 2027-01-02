/** What is the same for everything that an agent signs and adds to its memory. */

import { Refused, type Clock, type Gate } from "shared-auth";
import { flawOf, type Signed } from "shared-memory";
import { checkMessageId, OperationError } from "shared-service";

/** How long the number and the time given for a new entry may wait for the signature. */
const MAX_WAIT_SECONDS = 60;
/** In a name or a title, which are shown in lists, one to a line. */
const UNPRINTABLE = /[\p{Cc}\u2028\u2029]/u;

export interface Sealed {
  readonly clientMessageId: string;
  readonly seal: Signed<unknown>["seal"];
}

/** The number and the time that the next entry has to be signed with. */
export async function nextTurn(book: { last(account: string): Promise<number> }, account: string, clock: Clock): Promise<{ id: number; at: number }> {
  return { id: await book.last(account) + 1, at: clock() };
}

/** The entry as its author signed it. Refused when the signature is for anything else, or the turn is not its own. */
export async function signedEntry<Content>(
  { gate, clock, book }: { gate: Pick<Gate, "openRecord">; clock: Clock; book: { last(account: string): Promise<number> } },
  account: string, kind: "note" | "domain", content: Content, { clientMessageId, seal }: Sealed,
): Promise<Signed<Content>> {
  checkMessageId(clientMessageId);
  const record = gate.openRecord(seal);
  const entry: Signed<Content> = { id: record.seq, messageId: clientMessageId, at: record.createdAt, content, seal: { ...seal } };
  const flaw = flawOf(gate, account, kind, entry);
  if (flaw !== null) throw new Refused(flaw, "The signature is for something else");
  const next = await nextTurn(book, account, clock);
  if (entry.id !== next.id || Math.abs(next.at - entry.at) > MAX_WAIT_SECONDS) throw outOfTurn();
  return entry;
}

/** What lies under its message number from now on: this entry, or the same one sent before. */
export async function enter<Content>(
  book: { add(account: string, entry: Signed<Content>): Promise<Signed<Content> | null> }, account: string, entry: Signed<Content>,
): Promise<Signed<Content>> {
  const kept = await book.add(account, entry);
  if (kept === null) throw outOfTurn();
  if (!isSame(kept.content, entry.content)) {
    throw new OperationError("CONFLICT", `Niczego nie zapisano: pod numerem ${entry.messageId} jest już co innego, zapisane jako ${kept.id}`);
  }
  return kept;
}

export function isSame(one: unknown, other: unknown): boolean {
  return JSON.stringify(one) === JSON.stringify(other);
}

/** One line with nothing around it. Nothing is trimmed here: every sign is signed. */
export function isLine(text: string, longest: number): boolean {
  return text !== "" && text === text.trim() && text.length <= longest && !UNPRINTABLE.test(text);
}

function outOfTurn(): OperationError {
  return new OperationError("OUT_OF_TURN", "W tej samej chwili zapisało się co innego na tym koncie; spróbuj jeszcze raz");
}
