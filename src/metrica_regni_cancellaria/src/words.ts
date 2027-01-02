/**
 * From a form to the word it comes from, so that „pieczęcią” is found by „pieczęć”. Polish words are known from the
 * spelling dictionary in words/. It lists the basic words with letters for the ways they are inflected, so a form is
 * taken apart when it is met: unfolding every form beforehand would take ten times the memory.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";

/** A way of making a form: take `strip` from the end of a word that has this letter and ends like `when`, and add the ending. */
interface Rule {
  readonly letter: string;
  readonly strip: string;
  readonly when: RegExp;
}

/** The letter of adjectives and the like that take „nie” in front. */
const WITH_NOT = "b";
const NOT = "nie";

/** Forms that the dictionary has as separate words, or does not tell from others. */
const IRREGULAR: Readonly<Record<string, string>> = {
  brat: "brata bracia braci braćmi braciom braciach", człowiek: "ludzie ludzi ludźmi ludziom ludziach", dziecko: "dzieci dziećmi dzieciom dzieciach",
  ksiądz: "księża księży księżmi księżom księżach", oko: "oczy oczu oczami oczyma oczom oczach", ucho: "uszy uszu uszami uszom uszach",
};

/** For words that the dictionary does not know, mostly names: these endings are cut off when at least MIN_STEM letters stay. */
const ENDINGS = [
  "iejszych", "iejszego", "owaniem", "owania", "owanie", "iejsza", "iejszy", "ajacych", "ajacego", "ajacy", "ajaca", "osciami", "osciach", "osci", "oscia", "osc",
  "ami", "ach", "ego", "emu", "ymi", "imi", "ych", "ich", "owi", "ow", "om", "em", "ie", "ia", "iu", "ej", "ym", "im", "a", "e", "i", "o", "u", "y",
];
const MIN_STEM = 4;
/** Longer ones are sums and keys rather than words. */
const MAX_WORD = 64;
const REMEMBERED = 50_000;
const TOKEN = /[\p{L}\p{N}][\p{L}\p{N}\p{M}]*/gu;

export interface Token {
  /** In small letters. */
  readonly word: string;
  /** Where in the text it begins. */
  readonly from: number;
}

/** Single letters are left out; single digits stay. */
export function* tokensOf(text: string): Generator<Token> {
  for (const { 0: found, index } of text.matchAll(TOKEN)) {
    const word = found.normalize("NFC").toLowerCase();
    if (word.length <= MAX_WORD && (word.length > 1 || /\p{N}/u.test(word))) yield { word, from: index };
  }
}

export class Words {
  /** Basic words with the letters of their inflections. */
  readonly #letters = new Map<string, string>();
  readonly #rules = new Map<string, Rule[]>();
  readonly #irregular = new Map(Object.entries(IRREGULAR).flatMap(([word, forms]) => forms.split(" ").map((form) => [form, word] as const)));
  readonly #longestEnding: number;
  readonly #remembered = new Map<string, readonly string[]>();

  /** directory: where pl_PL.aff and pl_PL.dic lie. */
  constructor(directory: string) {
    const read = (name: string) => new TextDecoder("iso-8859-2").decode(readFileSync(join(directory, name))).split(/\r?\n/);
    const conditions = new Map<string, RegExp>();
    for (const line of read("pl_PL.aff")) {
      const [kind, letter, strip, added, when] = line.trim().split(/\s+/);
      // The first line of a letter only counts the rest.
      if (kind !== "SFX" || when === undefined) continue;
      if (!conditions.has(when)) conditions.set(when, new RegExp(`${when === "." ? "" : when}$`, "u"));
      const ending = plain(added!);
      const rules = this.#rules.get(ending) ?? [];
      rules.push({ letter: letter!, strip: plain(strip!), when: conditions.get(when)! });
      this.#rules.set(ending, rules);
    }
    for (const line of read("pl_PL.dic").slice(1)) {
      const [word, letters = ""] = line.trim().split("/");
      // A name and a common word may be written alike.
      if (word) this.#letters.set(word.toLowerCase(), (this.#letters.get(word.toLowerCase()) ?? "") + letters);
    }
    this.#longestEnding = Math.max(...[...this.#rules.keys()].map((ending) => ending.length));
    if (this.#letters.size < 1000 || this.#rules.size < 100) throw new Error(`There is no dictionary in ${directory}`);
  }

  /** Under which words a word of a note is listed. Several when nobody can tell without the sentence. */
  keysOf(word: string): readonly string[] {
    let keys = this.#remembered.get(word);
    if (keys === undefined) {
      const basic = this.#basicOf(word);
      keys = basic.length > 0 ? [...new Set(basic.map(fold))] : [stem(fold(word))];
      if (this.#remembered.size >= REMEMBERED) this.#remembered.clear();
      this.#remembered.set(word, keys);
    }
    return keys;
  }

  /** What to look for when somebody asks for this word. Whoever types „ksiega” means „księga”. */
  keysAsked(word: string): readonly string[] {
    return [...new Set([...this.keysOf(word), fold(word)])];
  }

  #basicOf(form: string): string[] {
    const found = new Set<string>();
    const irregular = this.#irregular.get(form);
    if (irregular !== undefined) found.add(irregular);
    this.#takeApart(form, "", found);
    if (found.size === 0 && form.startsWith(NOT)) this.#takeApart(form.slice(NOT.length), WITH_NOT, found);
    return [...found];
  }

  /** needed: a letter that the basic word has to have besides that of the rule. */
  #takeApart(form: string, needed: string, found: Set<string>): void {
    if (this.#letters.get(form)?.includes(needed)) found.add(form);
    for (let length = 0; length <= Math.min(this.#longestEnding, form.length - 1); length += 1) {
      const beginning = form.slice(0, form.length - length);
      for (const { letter, strip, when } of this.#rules.get(form.slice(form.length - length)) ?? []) {
        const word = beginning + strip;
        const letters = this.#letters.get(word);
        if (letters?.includes(letter) && letters.includes(needed) && when.test(word)) found.add(word);
      }
    }
  }
}

/** "0" stands for nothing, and after a slash come letters that Polish does not use. */
function plain(part: string): string {
  return part === "0" ? "" : part.split("/")[0]!;
}

/** Without the marks over and under letters. */
function fold(word: string): string {
  return word.replaceAll("ł", "l").normalize("NFD").replace(/\p{M}/gu, "");
}

function stem(word: string): string {
  const ending = ENDINGS.find((one) => word.endsWith(one) && word.length - one.length >= MIN_STEM);
  return ending === undefined ? word : word.slice(0, -ending.length);
}
