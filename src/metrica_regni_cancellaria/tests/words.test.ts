import assert from "node:assert/strict";
import { join } from "node:path";
import { test } from "node:test";
import { tokensOf, Words } from "../src/words.ts";

const words = new Words(join(import.meta.dirname, "../words"));
/** Whether a question about the first word finds a note with the second one. */
const finds = (asked: string, written: string) => words.keysAsked(asked).some((key) => words.keysOf(written).includes(key));

test("a word is found in its forms", () => {
  const forms = {
    pieczęć: "pieczęci pieczęcią pieczęciami", zegar: "zegara zegarem zegary zegarów zegarze", księga: "księgi księdze ksiąg księgami", urząd: "urzędu urzędzie urzędów",
    szlachcic: "szlachcica szlachcice szlachciców", brat: "brata bracia braci braćmi", człowiek: "ludzie ludźmi człowieka", agent: "agenci agentów agentem",
    dobry: "dobrego dobrzy niedobry niedobrych", pisać: "pisał pisze napisać pisały", waszmość: "waszmości waszmością",
  };
  for (const [word, all] of Object.entries(forms)) {
    for (const form of all.split(" ").filter((one) => one !== "napisać")) {
      assert.ok(finds(word, form), `${word} -> ${form}`);
      assert.ok(finds(form, word), `${form} -> ${word}`);
    }
  }
});

test("names and words that the dictionary does not know are found too", () => {
  for (const [word, form] of [["Kodeks", "Kodeksa"], ["Geminiusz", "Geminiusza"], ["Mimir", "Mimirowi"], ["Hugin", "Huginem"], ["backup", "backupu"]] as const) {
    assert.ok(finds(word.toLowerCase(), form.toLowerCase()), `${word} -> ${form}`);
  }
  // Without the marks over the letters, at least in the basic form.
  for (const [typed, meant] of [["ksiega", "księgę"], ["pieczec", "pieczęcią"], ["zrodlo", "źródła"]] as const) assert.ok(finds(typed, meant), `${typed} -> ${meant}`);
});

test("different words stay different", () => {
  for (const [one, other] of [["zegar", "zegarmistrz"], ["brat", "brać"], ["pieczęć", "piec"], ["agent", "agencja"], ["niebo", "bo"], ["niemy", "my"]] as const) {
    assert.ok(!finds(one, other), `${one} -> ${other}`);
  }
});

test("a text is cut into words with their places", () => {
  const text = "Żółw e\u0301t 42 i forum_ministerium,\n0.1.0 🕰 x";
  const tokens = [...tokensOf(text)];
  assert.deepEqual(tokens.map(({ word }) => word), ["żółw", "ét", "42", "forum", "ministerium", "0", "1", "0"]);
  assert.ok(tokens.slice(2).every(({ word, from }) => text.startsWith(word, from)));
  assert.deepEqual([...tokensOf("a".repeat(65))], []);
});

test("without its dictionary nothing starts", () => {
  assert.throws(() => new Words("/nonexistent"), /ENOENT/);
});
