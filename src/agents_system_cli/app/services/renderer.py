"""Render the same menu contract for humans, agents and JSON clients."""

from __future__ import annotations

import logging


from dataclasses import asdict
import json
import os
import shutil
import sys
import textwrap
from typing import Any

from ..models import ApiResult
from lib.modules_catalog import ModulesCatalog, Module, Command, Flag
from lib.configuration import Configuration
from lib.unix_socket.models import Response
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
        ("--interactive", "interaktywna konsola"),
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
        lines += ["", self._style("Pomoc sekcji: ", "2") + "asystem <sekcja> --help"]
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

    def section_help(self, name: str, section: Module) -> ApiResult:
        if self._mode in {"json", "agent"}:
            payload = {
                "schema_version": 1,
                "kind": "asystem-agent-section" if self._mode == "agent" else "asystem-menu-manifest",
                "path": [name],
                "section": section.section_name,
                "module_name": section.module_name,
                "menu_name": section.menu_name,
                "description": section.description,
                "usage": section.usage,
                "commands": [self._command_payload(command) for command in section.commands.values()],
            }
            return self._json(payload, compact=self._mode == "agent")
        lines = [self._style(section.menu_name or name, "1;36")]
        lines += textwrap.wrap(section.description, max(40, min(shutil.get_terminal_size((100, 24)).columns, 110)))
        lines += ["", self._heading("Użycie"), "  " + (section.usage or f"asystem {name} <komenda> [flagi]"), ""]
        lines.append(self._heading("Komendy"))
        lines += self._rows([(command.name, None, command.description) for command in section.commands.values()])
        lines += ["", self._style("Pomoc komendy: ", "2") + f"asystem {name} <komenda> --help"]
        return ApiResult(stdout="\n".join(lines) + "\n", data=section)

    def command_help(self, section_name: str, command: Command) -> ApiResult:
        if self._mode in {"json", "agent"}:
            return self._json({
                "schema_version": 1,
                "kind": "asystem-agent-command" if self._mode == "agent" else "asystem-command-help",
                "path": [section_name, command.name],
                "command": self._command_payload(command),
            }, compact=self._mode == "agent")
        lines = [self._style(f"{section_name} {command.name}", "1;36")]
        lines += textwrap.wrap(command.description, max(40, min(shutil.get_terminal_size((100, 24)).columns, 110)))
        lines += ["", self._heading("Użycie"), "  " + command.usage]
        if len(command.flags) > 0:
            lines += ["", self._heading("Flagi")]
            rows = []
            for flag in command.flags:
                tokens = [item for item in (flag.short, flag.long, *flag.aliases) if item]
                suffix = " VALUE" if flag.takes_value else ""
                required = " (wymagana)" if flag.required else ""
                rows.append((", ".join(tokens) + suffix, None, f"{flag.description}{required}"))
            lines += self._rows(rows, name_code="36")
        return ApiResult(stdout="\n".join(lines) + "\n", data=command)

    def command_result(self, response: Any) -> ApiResult:
        if self._mode in {"json", "agent"}:
            return self._json(response, compact=self._mode == "agent")
        if isinstance(response, dict) and "message" in response:
            message = str(response["message"])
        elif isinstance(response, str):
            message = response
        elif response is None:
            message = ""
        else:
            message = json.dumps(response, ensure_ascii=False)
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
    def _command_payload(command: Command) -> dict[str, Any]:
        return {
            "name": command.name,
            "method": command.method,
            "description": command.description,
            "usage": command.usage,
            "implementation_status": command.implementation_status,
            "flags": [asdict(flag) for flag in command.flags],
            "input": asdict(command.input) if command.input is not None else None,
            "exclusive_groups": [asdict(group) for group in command.exclusive_groups],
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
