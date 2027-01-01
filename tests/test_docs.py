"""The documentation agrees with itself and with the code: pages, links, commands, settings and paths."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "internal_scripts"))
sys.dont_write_bytecode = True  # internal_scripts is installed with the system: no caches in it

import build_docs

LANGUAGES = tuple(build_docs.site()["languages"])
CODE = re.compile(r"`([^`\n]+)`")
REPOSITORY_PATH = re.compile(r"(?:src|install|resources|internal_scripts|host_scripts|tests|agents|docs)/[\w./*-]*")
README = "README.md"


def page(language: str, name: str) -> str:
    return (ROOT / "docs" / language / f"{name}.md").read_text(encoding="utf-8")


def every_text() -> dict[str, str]:
    texts = {f"{language}/{name}": page(language, name) for language in LANGUAGES for name in build_docs.page_names()}
    return {**texts, README: (ROOT / README).read_text(encoding="utf-8")}


def commands() -> dict[str, dict[str, set[str]]]:
    """{how the user calls the module: {command: its long flags}}"""
    registered = json.loads((ROOT / "resources/agents-system.module.template.json").read_text())["children"]
    sections = {module["module_name"]: module["section_name"] or module["module_name"] for module in registered}
    found = {}
    for path in (ROOT / "src").glob("*/resources/*.module.json"):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        name = manifest["module_name"]
        caller = "agents-services" if name == "agents_services_runtime" else f"asystem {sections.get(name, 'system')}"
        found[caller] = {one["name"]: {flag["long"] for flag in one.get("flags", [])} for one in manifest["commands"]}
    return found


class DocumentationTests(unittest.TestCase):
    def test_no_page_is_missing_and_no_link_is_dead(self) -> None:
        self.assertEqual(build_docs.problems(), [])
        for name in (README, "CHANGELOG.md"):
            self.assertEqual(build_docs.dead_links(ROOT / name), [])

    def test_both_languages_have_the_same_chapters_and_examples(self) -> None:
        for name in build_docs.page_names():
            with self.subTest(name):
                shapes = [[level for level, _, _ in build_docs.headings(page(language, name))] for language in LANGUAGES]
                self.assertEqual(shapes[0], shapes[1])
                blocks = [re.findall(r"^```(\w*)$", page(language, name), re.MULTILINE) for language in LANGUAGES]
                self.assertEqual(blocks[0], blocks[1])
                rows = [len(re.findall(r"^\|", page(language, name), re.MULTILINE)) for language in LANGUAGES]
                self.assertEqual(rows[0], rows[1])

    def test_the_reference_lists_every_command_with_exactly_its_flags(self) -> None:
        for language in LANGUAGES:
            written = CODE.findall(page(language, "commands"))
            for caller, known in commands().items():
                for command, flags in known.items():
                    with self.subTest(language=language, command=f"{caller} {command}"):
                        uses = [one for one in written if re.match(rf"{re.escape(caller)} {re.escape(command)}(?![\w-])", one)]
                        self.assertTrue(uses, "not on the page")
                        self.assertEqual({flag for one in uses for flag in re.findall(r"--[a-z][a-z-]*", one)}, flags)

    def test_no_text_teaches_a_command_that_does_not_exist(self) -> None:
        known = commands()
        for name, text in every_text().items():
            code = "\n".join([*CODE.findall(text), *(match[0] for match in build_docs.CODE_BLOCK.finditer(text))])
            for caller, command in re.findall(r"\b(asystem [a-z_-]+|agents-services) ([a-z][a-z_-]+)", code):
                if caller in known:
                    with self.subTest(text=name, command=f"{caller} {command}"):
                        self.assertIn(command, known[caller])

    def test_every_setting_on_the_page_exists(self) -> None:
        template = json.loads((ROOT / "resources/app_env.template.json").read_text())
        names = {one["name"] for one in template["variables"]}
        for language in LANGUAGES:
            with self.subTest(language):
                text = page(language, "configuration")
                written = {name for row in re.findall(r"^\| (`[A-Z_`, ]+`) \|", text, re.MULTILINE) for name in CODE.findall(row)}
                self.assertTrue(written)
                self.assertLessEqual(written, names)

    def test_every_path_named_in_the_texts_exists(self) -> None:
        for name, text in every_text().items():
            for path in CODE.findall(build_docs.CODE_BLOCK.sub("", text)):
                if REPOSITORY_PATH.fullmatch(path):
                    with self.subTest(text=name, path=path):
                        self.assertTrue(list(ROOT.glob(path.rstrip("/"))), "no such path")

    @unittest.skipUnless(importlib.util.find_spec("markdown_it"), "needs python3-markdown-it")
    def test_the_site_builds_and_its_pages_lead_to_each_other(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "site"
            build_docs.main([str(output)])
            for language in LANGUAGES:
                for name in build_docs.page_names():
                    with self.subTest(language=language, page=name):
                        built = output / language / f"{name}.html"
                        text = built.read_text(encoding="utf-8")
                        self.assertNotIn("$", re.sub(r"<pre>.*?</pre>", "", text, flags=re.DOTALL))
                        for link in re.findall(r'(?:href|src)="([^"#:]+)(?:#[^"]*)?"', text):
                            self.assertTrue((built.parent / link).exists(), link)
                self.assertTrue(json.loads((output / language / "search.json").read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
