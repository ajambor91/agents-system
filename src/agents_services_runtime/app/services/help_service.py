"""Help of the commands, straight from the manifest."""
from __future__ import annotations

from typing import Any


class HelpService:
    def __init__(self, manifests: dict[str, Any]) -> None:
        self._manifests = manifests

    def help(self, method_name: str | None = None) -> dict[str, Any]:
        """One command's usage, or the list of all when no such command is named."""
        commands = self._manifests["commands"]
        named = [command for command in commands if command["name"] == method_name]
        lines = [] if named else [self._manifests["description"], ""]
        for command in named or commands:
            lines += [command["usage"], f"    {command['description']}"]
            if named:
                lines += [f"    {flag['long']}  {flag['description']}" for flag in command["flags"]]
        return {"status": True, "message": "\n".join(lines)}
