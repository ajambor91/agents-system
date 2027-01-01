#!/usr/bin/env python3
"""Build the documentation site from docs/pl and docs/en, or only check it.

usage: build_docs.py [--check] [OUTPUT]   (OUTPUT: default build/site)

The pages are plain Markdown, readable on GitHub as they are; docs/site.json holds their
order. A link to another file of the repository leads to GitHub on the site. A page that
is missing in one language, or a link or an anchor that leads nowhere, stops the build.
--check needs only the standard library; building needs markdown-it-py.
"""
from __future__ import annotations

import html
import json
from pathlib import Path
import re
import shutil
from string import Template
import sys

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
LINK = re.compile(r"(?<!\\)\[(?:[^\[\]]|\[[^\]]*\])*\]\(([^)\s]+)\)")
HEADING = re.compile(r"^(#{1,3}) +(.+?) *$", re.MULTILINE)
CODE_BLOCK = re.compile(r"^(```|~~~).*?^\1 *$", re.MULTILINE | re.DOTALL)


def site() -> dict:
    return json.loads((DOCS / "site.json").read_text(encoding="utf-8"))


def page_names() -> list[str]:
    return [page for section in site()["sections"] for page in section["pages"]]


def headings(text: str) -> list[tuple[int, str, str]]:
    """(level, title, anchor); the anchors are those that GitHub makes."""
    found, used = [], {}
    for marks, title in HEADING.findall(CODE_BLOCK.sub("", text)):
        title = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title).replace("`", "")
        anchor = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        count = used[anchor] = used.get(anchor, -1) + 1
        found.append((len(marks), title, f"{anchor}-{count}" if count else anchor))
    return found


def problems() -> list[str]:
    names, found = page_names(), []
    for language in site()["languages"]:
        written = {path.stem for path in (DOCS / language).glob("*.md")}
        found += [f"docs/{language}/{name}.md is in site.json, but there is no such page" for name in names if name not in written]
        found += [f"docs/{language}/{name}.md is missing in site.json" for name in sorted(written - set(names))]
        for name in sorted(written):
            found += dead_links(DOCS / language / f"{name}.md")
    return found


def dead_links(page: Path) -> list[str]:
    found = []
    for link in LINK.findall(CODE_BLOCK.sub("", page.read_text(encoding="utf-8"))):
        target, _, anchor = link.partition("#")
        if re.match(r"[a-z]+:", link):
            continue
        path = (page.parent / target).resolve() if target else page
        is_alive = path.exists() and path.is_relative_to(ROOT)
        if is_alive and anchor and path.suffix == ".md":
            is_alive = anchor in {one[2] for one in headings(path.read_text(encoding="utf-8"))}
        if not is_alive:
            found.append(f"{page.relative_to(ROOT)}: dead link {link}")
    return found


class Builder:
    def __init__(self, output: Path) -> None:
        from markdown_it import MarkdownIt
        self._site, self._output = site(), output
        self._markdown = MarkdownIt("commonmark").enable("table")
        self._template = Template((DOCS / "assets/page.html").read_text(encoding="utf-8"))

    def build(self) -> None:
        shutil.copytree(DOCS / "assets", self._output / "assets", ignore=shutil.ignore_patterns("*.html"))
        shutil.copy(DOCS / "assets/index.html", self._output / "index.html")
        for language in self._site["languages"]:
            (self._output / language).mkdir()
            texts = {name: (DOCS / language / f"{name}.md").read_text(encoding="utf-8") for name in page_names()}
            titles = {name: headings(text)[0][1] for name, text in texts.items()}
            for name, text in texts.items():
                (self._output / language / f"{name}.html").write_text(self._page(language, name, text, titles), encoding="utf-8")
            index = [section for name, text in texts.items() for section in sections_of(name, text, titles[name])]
            (self._output / language / "search.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")

    def _page(self, language: str, name: str, text: str, titles: dict[str, str]) -> str:
        words = self._site["languages"][language]
        other = next(one for one in self._site["languages"] if one != language)
        links = [f'<li><a href="#{anchor}">{html.escape(title)}</a></li>' for level, title, anchor in headings(text) if level == 2]
        return self._template.substitute(
            {key: html.escape(value) for key, value in words.items() if key not in ("name", "source", "next", "previous")},
            language=language, page=name, title=html.escape(titles[name]), description=html.escape(first_sentence(text)),
            other_language=other, other_name=self._site["languages"][other]["name"], repository=self._site["repository"],
            navigation=self._navigation(language, name, titles), content=self._content(language, name, text),
            toc=f'<h2>{html.escape(words["on_page"])}</h2><ul>{"".join(links)}</ul>' if links else "",
            neighbours=self._neighbours(name, titles, words),
            source=self._on_github(DOCS / language / f"{name}.md"), source_text=html.escape(words["source"]),
        )

    def _navigation(self, language: str, current: str, titles: dict[str, str]) -> str:
        return "\n".join(
            f"<h2>{html.escape(section[language])}</h2><ul>" + "".join(
                f'<li><a href="{name}.html"{" aria-current=page" if name == current else ""}>{html.escape(titles[name])}</a></li>'
                for name in section["pages"]) + "</ul>"
            for section in self._site["sections"])

    def _neighbours(self, name: str, titles: dict[str, str], words: dict[str, str]) -> str:
        names = page_names()
        place = names.index(name)
        links = [f'<a href="{names[other]}.html">{html.escape(words[word])}: {html.escape(titles[names[other]])}</a>'
                 for other, word in ((place - 1, "previous"), (place + 1, "next")) if 0 <= other < len(names)]
        return f'<div class="neighbours">{"".join(links)}</div>'

    def _content(self, language: str, name: str, text: str) -> str:
        rendered = self._markdown.render(text)
        anchors = iter(headings(text))

        def heading(match: re.Match) -> str:
            level, inner = match.groups()
            anchor = next(anchors)[2]
            return f'<h{level} id="{anchor}"><a class="anchor" href="#{anchor}">{inner}</a></h{level}>'

        def link(match: re.Match) -> str:
            return f'{match[1]}="{self._address(DOCS / language, html.unescape(match[2]))}"'

        rendered = re.sub(r"<h([123])>(.*?)</h\1>", heading, rendered)
        rendered = re.sub(r'\b(href|src)="([^"#][^"]*)"', link, rendered)
        return rendered.replace("<table>", '<div class="table"><table>').replace("</table>", "</table></div>")

    def _address(self, directory: Path, link: str) -> str:
        from urllib.parse import unquote
        if re.match(r"[a-z]+:", link):
            return html.escape(link)
        target, mark, anchor = link.partition("#")
        path = (directory / unquote(target)).resolve()
        if path.is_relative_to(DOCS / "assets") or (path.suffix == ".md" and path.parent.parent == DOCS and path.stem in page_names()):
            return html.escape(re.sub(r"\.md$", ".html", target) + mark + anchor)
        return html.escape(self._on_github(path) + mark + anchor)

    def _on_github(self, path: Path) -> str:
        kind = "tree" if path.is_dir() else "blob"
        return f'{self._site["repository"]}/{kind}/{self._site["branch"]}/{path.relative_to(ROOT).as_posix()}'


def sections_of(name: str, text: str, title: str) -> list[dict[str, str]]:
    """What the search looks through: one entry for each heading."""
    found, lines, is_code = [], [], False
    anchors = iter(headings(text))
    for line in text.splitlines():
        is_code ^= line.startswith(("```", "~~~"))
        if not is_code and HEADING.match(line):
            _, heading, anchor = next(anchors)
            lines = []
            found.append({"page": title, "heading": heading, "url": f"{name}.html#{anchor}", "lines": lines})
        else:
            lines.append(line)
    return [{**{key: one[key] for key in ("page", "heading", "url")},
             "text": " ".join(re.sub(r"[`*|#>]|\]\([^)]*\)|\[", " ", " ".join(one["lines"])).split())} for one in found]


def first_sentence(text: str) -> str:
    paragraph = next((part for part in text.split("\n\n")[1:] if part and part[0] not in "#>|`-!"), "")
    return re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", " ".join(paragraph.split())).replace("`", "").replace("*", "")[:200]


def main(arguments: list[str]) -> int:
    if found := problems():
        print("\n".join(found), file=sys.stderr)
        return 1
    if "--check" in arguments:
        return 0
    output = Path(arguments[0] if arguments else ROOT / "build/site").resolve()
    if output.exists():
        print(f"{output} exists already; give another directory or remove it", file=sys.stderr)
        return 1
    Builder(output).build()
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
