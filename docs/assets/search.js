// Plain search over search.json, which internal_scripts/build_docs.py writes for each language.
const input = document.getElementById("search");
const results = document.getElementById("results");
const plain = (text) => text.toLowerCase().replaceAll("ł", "l").normalize("NFD").replace(/\p{M}/gu, "");
let sections;

async function load() {
  sections ??= fetch(input.dataset.index).then((answer) => answer.json()).then((all) => all.map((one) => ({ ...one, title: plain(one.heading), text: plain(one.text) })));
  return sections;
}

async function show() {
  const words = plain(input.value).split(/\s+/).filter(Boolean);
  const all = await load();
  const found = words.length === 0 ? [] : all
    .filter((one) => words.every((word) => one.title.includes(word) || one.text.includes(word)))
    .map((one) => ({ one, rank: words.filter((word) => one.title.includes(word)).length }))
    .sort((a, b) => b.rank - a.rank).slice(0, 12).map(({ one }) => one);
  results.replaceChildren(...found.map((one) => {
    const link = Object.assign(document.createElement("a"), { href: one.url, textContent: one.heading });
    link.append(Object.assign(document.createElement("small"), { textContent: one.page }));
    const item = document.createElement("li");
    item.append(link);
    return item;
  }));
  if (words.length > 0 && found.length === 0) results.append(Object.assign(document.createElement("li"), { textContent: input.dataset.nothing }));
  results.hidden = words.length === 0;
}

input.addEventListener("input", show);
input.addEventListener("focus", () => void load());
document.addEventListener("keydown", (event) => {
  if (event.key === "/" && document.activeElement !== input) {
    event.preventDefault();
    input.focus();
  } else if (event.key === "Escape") results.hidden = true;
  else if (event.key === "Enter" && document.activeElement === input) results.querySelector("a")?.click();
});
document.addEventListener("click", (event) => {
  if (!event.target.closest(".search")) results.hidden = true;
});
// On a narrow screen the contents start folded.
if (matchMedia("(max-width: 60rem)").matches) document.querySelector(".menu details").open = false;
