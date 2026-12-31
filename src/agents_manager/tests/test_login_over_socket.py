"""A login from the command of the user to OpenClaw and back, over the real socket and pseudo-terminal.

Only `runuser` (it needs root) and OpenClaw itself (a shell script here) are replaced.
"""
from __future__ import annotations

import grp
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager.app.services.app_service import AppService
from agents_manager_runtime.app.application import Application
from agents_manager_runtime.app.open_claw import OpenClawFacade
from lib.runtime import Runtime, RuntimeSettings

OPENCLAW = r"""#!/bin/sh
case "$*" in
  "models status --agent mimir --json")
    [ -e "$STATE/saved" ] && missing= || missing='"openai"'
    echo "startup banner"
    echo "{\"resolvedDefault\": \"openai/gpt\", \"auth\": {\"missingProvidersInUse\": [$missing]}}" ;;
  "models auth login --provider openai --agent mimir --device-code --profile-id openai:mimir")
    [ -t 0 ] || { echo "needs a terminal"; exit 1; }
    echo run >> "$STATE/starts"
    printf 'URL: https://auth.example/device\nCode: ABCD-12345\nexpires in 15 minutes\n'
    while [ ! -e "$STATE/confirmed" ]; do sleep 0.05; done
    touch "$STATE/saved"
    echo "Auth profile: openai:mimir (openai/oauth)" ;;
  *) echo "unexpected: $*" >&2; exit 9 ;;
esac
"""


class LoginOverSocketTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name)
        agent = self.state / "mimir"
        agent.mkdir()
        (agent / "config.json").write_text(json.dumps({
            "schema_version": 1, "kind": "agent-config", "name": "mimir", "user": "mimir", "model": "openai/gpt"}))
        (self.state / "agents.json").write_text(json.dumps({"mimir": str(agent)}))
        openclaw = self.state / "openclaw"
        openclaw.write_text(OPENCLAW)
        openclaw.chmod(0o700)
        configuration = type("Configuration", (), {
            "SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET": str(self.state / "manager.sock"),
            "MAX_MESSAGE_BYTES_BASE": "1024", "MAX_MESSAGE_BYTES_MULTIPLIER": "1024",
            "INSTALLED_AGENTS_LIST_PATH": str(self.state / "agents.json"), "AGENT_CONFIG_FILE": "config.json",
        })()
        real = OpenClawFacade._user_command

        def without_runuser(facade: OpenClawFacade, command: list[str]) -> list[str]:
            marker = real(facade, command)[real(facade, command).index("openclaw") - 1]
            return ["env", f"STATE={self.state}", f"PATH={self.state}:{os.environ['PATH']}",
                    "sh", "-c", 'printf "%s\\n" "$0" >&2; exec "$@"', marker, *command]

        patcher = patch.object(OpenClawFacade, "_user_command", without_runuser)
        patcher.start()
        self.addCleanup(patcher.stop)
        started = threading.Event()
        settings = RuntimeSettings(self.state / "manager.sock", socket_group=grp.getgrgid(os.getgid()).gr_name)
        runtime = Runtime.for_application(Application(configuration), settings, on_started=started.set)
        thread = threading.Thread(target=runtime.run, daemon=True)
        thread.start()
        self.assertTrue(started.wait(5))
        self.addCleanup(thread.join, 5)
        self.addCleanup(runtime.stop)
        self.client = AppService(configuration)
        self.addCleanup(self.client.exec, "login", {"name": "mimir", "cancel": True})

    def call(self, name: str, **flags) -> dict:
        answer = self.client.exec(name, {"name": "mimir", **flags})
        self.assertIs(answer["status"], True, answer)
        return answer

    def test_a_code_is_given_kept_and_confirmed(self) -> None:
        first = self.call("login")
        self.assertIn("ABCD-12345", first["message"])
        self.assertEqual(self.call("login")["result"], first["result"], "the connection of the first request is closed")
        status = self.call("login_status")["result"]["details"]
        self.assertEqual((status["status"], status["ready"], status["user_code"]), ("login_waiting", False, "ABCD-12345"))
        (self.state / "confirmed").touch()
        deadline = time.monotonic() + 5
        while status["status"] == "login_waiting" and time.monotonic() < deadline:
            status = self.call("login_status")["result"]["details"]
        self.assertEqual((status["status"], status["ready"], status["user_code"]), ("login_checked", True, None))
        self.assertEqual((self.state / "starts").read_text(), "run\n", "OpenClaw was started once")

    def test_a_cancelled_login_saves_nothing(self) -> None:
        self.call("login")
        self.assertEqual(self.call("login", cancel=True)["result"]["details"]["status"], "login_cancelled")
        (self.state / "confirmed").touch()
        time.sleep(0.3)
        self.assertFalse((self.state / "saved").exists())
        self.assertEqual(self.call("login", cancel=True)["result"]["details"]["status"], "login_not_pending")

    def test_an_unknown_agent_is_an_answer_with_a_reason(self) -> None:
        answer = self.client.exec("login", {"name": "nobody"})
        self.assertIn("nobody nie jest zainstalowany", answer["message"])


if __name__ == "__main__":
    unittest.main()
