
from __future__ import annotations

from dataclasses import dataclass, field

from .command import Command


@dataclass(slots=True)
class Module:
    module_name: str
    absolute_module_path: str
    section_name: str | None
    menu_name: str | None
    description: str
    commands: dict[str, Command]
    usage: str = ""
    # Runtimes that run this module, from the modules manifest ("main", ...).
    runtime: list[str] = field(default_factory=list)
