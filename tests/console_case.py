"""A real console over a temporary manifest with one module; the runtime socket is absent unless faked."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agents_system_cli import AgentsSystemCLI  # noqa: E402

APPLICATION = '''
class Application:
    def __init__(self, configuration):
        self.configuration = configuration
        self.calls = 0

    def execute(self, method_name, flags=None):
        self.calls += 1
        if method_name == "explode":
            raise RuntimeError("boom")
        return {"method": method_name, "flags": flags}

    def help(self, method_name=None, flags=None):
        return {"module_name": "example", "commands": [
            {"name": "check-new", "description": "Read data", "implementation_status": "implemented"},
            {"name": "later", "description": "Some day", "implementation_status": "not-implemented"},
        ]}
'''
ENTRYPOINT = """
from .app import Application

def get_main_app(configuration):
    return Application(configuration)
"""


def flag(name: str, **values) -> dict:
    return {"name": name, "short": None, "long": f"--{name}", "aliases": [], "description": name, "usage": f"--{name}",
            "takes_value": True, "type": "string", "required": False, "default": None, **values}


def command(name: str, flags: list[dict], **values) -> dict:
    return {"name": name, "method": name, "description": name, "usage": f"asystem demo {name}",
            "implementation_status": "implemented", "flags": flags, **values}


class ConsoleCase(unittest.TestCase):
    def commands(self) -> list[dict]:
        return [
            command("check-new", [
                flag("name", short="-n", aliases=["--label"], required=True),
                flag("count", type="integer", default=1),
                flag("path", short="-p", type="path"),
                flag("force", takes_value=False, type="boolean", default=False),
                flag("json", takes_value=False, type="boolean", default=False),
            ], method="inspect", timeout_seconds=42),
            command("start", [flag("run", takes_value=False, type="boolean", required=True, default=False),
                              flag("timeout", type="integer")]),
            command("explode", [flag("run", takes_value=False, type="boolean", required=True, default=False)]),
            command("choose", [flag("one", takes_value=False, type="boolean", default=False),
                               flag("two", takes_value=False, type="boolean", default=False)],
                    exclusive_groups=[{"members": ["one", "two"], "minimum": 1, "maximum": 1}]),
            command("later", [flag("name", required=True)], implementation_status="not-implemented"),
        ]

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        module = self.root / "example"
        module.mkdir()
        (module / "app.py").write_text(APPLICATION)
        (module / "__main__.py").write_text(ENTRYPOINT)
        module_manifest = module / "example.module.json"
        module_manifest.write_text(json.dumps({
            "schema_version": 1, "version": 1, "kind": "module-manifest", "module_name": "example",
            "menu_name": "Example", "description": "A module", "usage": "asystem demo <command>",
            "commands": self.commands(),
        }))
        manifest = self.root / "modules.json"
        manifest.write_text(json.dumps({
            "schema_version": 1, "version": 1, "kind": "agents-system-modules-manifest",
            "app_module_name": "agents_system", "manifest_absolute_path": str(manifest),
            "absolute_path": str(self.root), "app_dir": str(self.root),
            "children": [{
                "module_name": "example", "section_name": "demo", "is_menu_option": True, "is_runtime": False,
                "runtime": ["main"], "absolute_module_path": str(module), "manifest_path": str(module_manifest),
            }],
        }))

        class Settings:
            APP_NAME = "Agents System"
            MODULES_MANIFEST_PATH = str(manifest)
            SYSTEM_AGENT_RUNTIME_SOCKET = str(self.root / "missing.sock")
            MAX_MESSAGE_BYTES_BASE = "1024"
            MAX_MESSAGE_BYTES_MULTIPLIER = "1024"

        self.configuration = Settings()
        self.console = AgentsSystemCLI(self.configuration)

    def run_json(self, *arguments: str):
        result = self.console.run(["--json", *arguments])
        return result.exit_code, json.loads(result.stdout)

    def connect_runtime(self, **response) -> Mock:
        """Replace the socket client with a healthy fake; response: successful, result, error."""
        socket = Mock(is_connected=True)
        socket.is_healthy.return_value = True
        socket.send.return_value = SimpleNamespace(**{"successful": True, "result": None, "error": None, **response})
        self.console.socket_client = self.console.dispatcher.socket = socket
        self.console.dispatcher.loader = Mock()
        return socket
