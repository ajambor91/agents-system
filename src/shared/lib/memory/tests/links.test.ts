import assert from "node:assert/strict";
import { test } from "node:test";
import { linksIn } from "../src/index.ts";

test("marks in a text are found once each, and nothing else is taken for them", () => {
  assert.deepEqual(linksIn("Zob. #note:42, (#note:7) i #note:42. List: #letter:mimir:7f3a."), { notes: [42, 7], letters: ["mimir:7f3a"] });
  assert.deepEqual(linksIn("#letter:hugin_2:a.b-c_ #letter:bez #letter:Mimir:1"), { notes: [], letters: ["hugin_2:a.b-c"] });
  for (const text of ["słowo#note:1", "https://x.pl/#note:1", "##note:1", "&#note:1", "#note:0", "#note:x", "#notes:1", "# note:1", "#note:1234567890"]) {
    assert.deepEqual(linksIn(text), { notes: [], letters: [] }, text);
  }
  assert.equal(linksIn(Array.from({ length: 100 }, (_, number) => `#note:${number + 1}`).join(" ")).notes.length, 64);
});
