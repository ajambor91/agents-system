/** Marks in the text that point elsewhere: #note:42 to a note of the same memory, #letter:mimir:7f3a to a letter. */

export interface Links {
  readonly notes: readonly number[];
  /** As they stand in the list of letters. Whether there is such a letter, and for whom, only its service knows. */
  readonly letters: readonly string[];
}

/** Not inside a word or an address, such as https://example.org/#note:1. */
const LINK = /(?<![\p{L}\p{N}_#&/])#(?:note:([1-9][0-9]{0,8})(?![0-9])|letter:([a-z_][a-z0-9_-]{0,31}:[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9])?))/gu;
/** More would only make the lists grow; the text itself stays as it was written. */
const MAX_LINKS = 64;

/** Each once, in the order of the text. */
export function linksIn(text: string): Links {
  const notes = new Set<number>();
  const letters = new Set<string>();
  for (const [, note, letter] of text.matchAll(LINK)) {
    if (note !== undefined) notes.add(Number(note));
    else letters.add(letter!);
    if (notes.size + letters.size === MAX_LINKS) break;
  }
  return { notes: [...notes], letters: [...letters] };
}
