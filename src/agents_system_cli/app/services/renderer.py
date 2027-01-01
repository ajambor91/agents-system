"""Render the same menu contract for humans, agents and JSON clients."""

from __future__ import annotations

import logging


import json
import os
import shutil
import sys
import textwrap
from typing import Any

from ..models import ApiResult
from lib.modules_catalog import Module, ModulesCatalog
from lib.configuration import Configuration
LOGGER = logging.getLogger(__name__)


class Renderer:
    MODES = ("human", "human-raw", "agent", "json")
    _configuration: Configuration | None = None
    _mode: str | None = None
    _settings: type | None =None
    _color: str | None = None
    def __init__(self, configuration: Configuration, mode: str) -> None:
        self._configuration = configuration
        self._settings = type(configuration)
        self._mode = mode
        # Colors were enabled only in init_mode(), which nothing called.
        self.init_mode()


    def init_mode(self):
        if self._mode is None:
            raise Exception("Mode is None")

        self._color = self._mode == "human" and sys.stdout.isatty() and "NO_COLOR" not in os.environ

    def runtime_status(self, available) -> str:
        if available():
            return self._style("●", "32") + " runtime: " + self._style("połączony", "32") + "\n\n"
        return (
            self._style("●", "31") + " runtime: " + self._style("niedostępny", "31")
            + self._style(" · komendy działają lokalnie", "2") + "\n\n"
        )

    OUTPUT_MODES = (
        ("--human", "czytelny, kolorowy widok (domyślny)"),
        ("--human-raw", "czysty tekst bez kolorów"),
        ("--agent", "zwarty JSON dla agenta"),
        ("--json", "pełny JSON manifestu lub wyniku"),
    )

    def root_help(self, catalog: ModulesCatalog) -> ApiResult:
        sections, modules = self._menu_entries(catalog)
        if self._mode in {"json", "agent"}:
            LOGGER.debug("Rendering root help: mode=%s", self._mode)
            return self._json({
                "schema_version": 1,
                "kind": "asystem-agent-menu" if self._mode == "agent" else "asystem-menu",
                "path": [],
                "usage": "asystem <section> <command> [flags]",
                "sections": [self._section_summary(name, module) for name, module in sections + modules],
            }, compact=self._mode == "agent")

        lines = [self._style(self._settings.APP_NAME, "1;36"), ""]
        lines += [self._heading("Użycie"), "  asystem " + self._style("[tryb] <sekcja> <komenda> [flagi]", "2"), ""]
        if sections:
            lines.append(self._heading("Sekcje"))
            lines += self._rows([(name, module.menu_name, module.description) for name, module in sections])
            lines.append("")
        if modules:
            lines.append(self._heading("Moduły"))
            lines += self._rows([(name, None, module.description) for name, module in modules])
            lines.append("")
        lines.append(self._heading("Tryby wyjścia"))
        lines += self._rows([(flag, None, description) for flag, description in self.OUTPUT_MODES], name_code="36")
        lines += ["", self._style("Pomoc sekcji: ", "2") + "asystem <sekcja> --help",
                  self._style("Wersja: ", "2") + "asystem --version"]
        return ApiResult(stdout="\n".join(lines) + "\n", data=None)

    @staticmethod
    def _menu_entries(catalog: ModulesCatalog) -> tuple[list[tuple[str, Module]], list[tuple[str, Module]]]:
        """Menu sections under their section name, then other modules that have commands."""
        sections: list[tuple[str, Module]] = []
        modules: list[tuple[str, Module]] = []
        for module in catalog.modules.values():
            if not module.commands:
                continue
            if module.section_name:
                sections.append((module.section_name, module))
            else:
                modules.append((module.module_name, module))
        return sections, modules

    def _heading(self, text: str) -> str:
        # Same heading color as HelpRenderer (module and command help).
        return self._style(text, "1;35")

    def _rows(
        self,
        rows: list[tuple[str, str | None, str | None]],
        *,
        name_code: str = "1;33",
        indent: int = 2,
    ) -> list[str]:
        """Aligned name column; title (bold) and wrapped description beside it.

        Width is measured on plain text, so colors never shift the columns.
        """
        if not rows:
            return []
        column = max(len(name) for name, _, _ in rows) + 3
        width = max(40, min(shutil.get_terminal_size((100, 24)).columns, 110) - indent - column)
        lines: list[str] = []
        for name, title, description in rows:
            body: list[str] = []
            if title:
                body.append(self._style(title, "1"))
            if description:
                body += [self._style(line, "2") if title else line for line in textwrap.wrap(description, width)]
            body = body or [""]
            lines.append(" " * indent + self._style(name, name_code) + " " * (column - len(name)) + body[0])
            lines += [" " * (indent + column) + line for line in body[1:]]
        return lines

    # "status" of a result that is an answer, but not the work the user asked for.
    FAILED_STATUSES = ("failed", "denied", "timeout", "session_busy")

    @classmethod
    def _exit_code(cls, response: Any) -> int:
        status = response.get("status") if isinstance(response, dict) else None
        return 1 if status is False or status in cls.FAILED_STATUSES else 0

    def command_result(self, response: Any) -> ApiResult:
        """A failure ends with exit code 1; for a person it goes to stderr, like other errors."""
        exit_code = self._exit_code(response)
        if self._mode in {"json", "agent"}:
            result = self._json(response, compact=self._mode == "agent")
            result.exit_code = exit_code
            return result
        if isinstance(response, dict) and "message" in response:
            message = str(response["message"])
        elif isinstance(response, str):
            message = response
        elif response is None:
            message = ""
        else:
            message = json.dumps(response, ensure_ascii=False)
        if exit_code:
            return ApiResult(exit_code=exit_code, stderr=self._style(f"Błąd: {message}", "31") + "\n", data=response)
        return ApiResult(stdout=message + "\n" if message else "", data=response)

    def error(self, message: str, exit_code: int = 2) -> ApiResult:
        if self._mode in {"json", "agent"}:
            payload = {"ok": False, "error": message, "exit_code": exit_code}
            result = self._json(payload, compact=self._mode == "agent")
            result.exit_code = exit_code
            return result
        return ApiResult(exit_code=exit_code, stderr=self._style(f"Błąd: {message}", "31") + "\n")

    def _style(self, value: str, code: str) -> str:
        return f"\033[{code}m{value}\033[0m" if self._color else value

    @staticmethod
    def _section_summary(name: str, section: Module) -> dict[str, Any]:
        return {
            "name": name,
            "module_name": section.module_name,
            "menu_name": section.menu_name,
            "description": section.description,
            "commands": list(section.commands),
        }

    @staticmethod
    def _json(value: Any, *, compact: bool = False) -> ApiResult:
        output = json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":") if compact else None,
            indent=None if compact else 2,
        ) + "\n"
        return ApiResult(stdout=output, data=value)
