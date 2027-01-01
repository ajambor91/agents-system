/** What callers give, checked before anything else happens. */

import { OperationError } from "shared-service";
import { MAX_IMPORTANCE, type Status, type ThreadEdit, type ThreadMark } from "./threads.ts";

export const MAX_BODY_BYTES = 16 * 1024;
export const MAX_SUMMARY_BYTES = 4 * 1024;
export const MAX_PAGE = 100;
const MAX_TITLE = 160;
const THREAD = /^t-[0-9a-f]{32}$/;
const MESSAGE = /^[0-9]{1,15}-[0-9]{1,15}$/;

/** Where a listener stopped. */
export interface ChangeMark {
  /** The name of the store's memory then, and the time by its clock. */
  readonly memory: string;
  readonly askedAt: number;
  /** The first change not yet heard of has this id or a later one. */
  readonly from: string;
}

export function isThread(id: string): boolean {
  return THREAD.test(id);
}

export function isMessage(id: string): boolean {
  return MESSAGE.test(id);
}

export function checkPage(first: number): void {
  if (first < 1 || first > MAX_PAGE) throw new OperationError("BAD_VALUE", `Strona ma od 1 do ${MAX_PAGE} pozycji`);
}

export function checkText(text: string, maxBytes: number, name: string): void {
  if (text.trim() === "" || Buffer.byteLength(text) > maxBytes) throw new OperationError("BAD_VALUE", `${name} musi mieć od 1 do ${maxBytes} bajtów`);
}

export function titleOf(title: string): string {
  if (title.trim().length > MAX_TITLE) throw new OperationError("BAD_VALUE", `Tytuł może mieć do ${MAX_TITLE} znaków`);
  return title.trim();
}

/** What is null or left out stays as it was. */
export function editOf({ title, importance, status }: { title?: string | null; importance?: number | null; status?: Status | null }): ThreadEdit {
  if (title == null && importance == null && status == null) throw new OperationError("BAD_VALUE", "Podaj, co zmienić");
  if (importance != null && (importance < 0 || importance > MAX_IMPORTANCE)) throw new OperationError("BAD_VALUE", `Ważność ma od 0 do ${MAX_IMPORTANCE}`);
  return { ...(title == null ? {} : { title: titleOf(title) }), ...(importance == null ? {} : { importance }), ...(status == null ? {} : { status }) };
}

export function threadCursor({ rank, id }: ThreadMark): string {
  return `${rank}.${id}`;
}

export function threadMarkOf(cursor: string): ThreadMark {
  const [, rank, id] = /^([0-9]{1,15})\.(.+)$/.exec(cursor) ?? [];
  if (id === undefined || !isThread(id)) throw new OperationError("BAD_VALUE", `To nie jest miejsce w spisie wątków: ${cursor}`);
  return { id, rank: Number(rank) };
}

export function changeCursor({ memory, askedAt, from }: ChangeMark): string {
  return `${memory}.${askedAt}.${from}`;
}

export function changeMarkOf(cursor: string): ChangeMark {
  const [, memory, askedAt, from] = /^([0-9a-f-]{1,36})\.([0-9]{1,15})\.([0-9]{1,15}-[0-9]{1,15})$/.exec(cursor) ?? [];
  if (from === undefined) throw new OperationError("BAD_VALUE", `To nie jest miejsce w historii zmian: ${cursor}`);
  return { memory: memory!, askedAt: Number(askedAt), from };
}
