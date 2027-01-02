/** BM25: a note is worth more the more often it has a word, the rarer that word is, and the shorter the note. */

import type { Posting } from "./entry.ts";

const SATURATION = 1.2;
const LENGTH_WEIGHT = 0.75;

export interface Corpus {
  readonly notes: number;
  /** The sum of the lengths of all of them. */
  readonly length: number;
}

export interface Found {
  readonly id: number;
  readonly score: number;
  /** Where in the text the word that counted most stands first; null when none of them is in the text. */
  readonly from: number | null;
}

/** asked: for every word of the question, the notes that have it under any of its keys. Best first, and of two alike the newer one. */
export function rank(asked: readonly (readonly (readonly Posting[])[])[], { notes, length }: Corpus, isWanted: (id: number) => boolean): Found[] {
  const found = new Map<number, { score: number; from: number; best: number }>();
  for (const keys of asked) {
    const gains = new Map<number, { gain: number; from: number }>();
    for (const postings of keys) {
      const rarity = Math.log(1 + (notes - postings.length + 0.5) / (postings.length + 0.5));
      for (const { id, times, from, length: own } of postings) {
        const gain = rarity * times * (SATURATION + 1) / (times + SATURATION * (1 - LENGTH_WEIGHT + LENGTH_WEIGHT * own * notes / length));
        // „zamku” may come from „zamek” or from „zamknąć”: it counts once, as what it is worth most.
        if (gain > (gains.get(id)?.gain ?? 0)) gains.set(id, { gain, from });
      }
    }
    for (const [id, { gain, from }] of gains) {
      if (!isWanted(id)) continue;
      const known = found.get(id) ?? { score: 0, from: -1, best: 0 };
      const isBetterPlace = from >= 0 && gain > known.best;
      found.set(id, { score: known.score + gain, from: isBetterPlace ? from : known.from, best: isBetterPlace ? gain : known.best });
    }
  }
  return [...found].map(([id, { score, from }]) => ({ id, score, from: from < 0 ? null : from })).sort((one, other) => other.score - one.score || other.id - one.id);
}
