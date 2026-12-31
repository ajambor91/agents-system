"""Several agents at once: from the commands of the user, over the real socket, to a stand-in for OpenClaw."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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
from agents_manager_runtime.app.services import ActivityService, RemovingService, ShellService
from agents_manager_runtime.runtime import Runtime

AGENTS = ("mimir", "sindri", "huggin")


class ConcurrentAgentsCase(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in self.agents():
            (self.root / name).mkdir()
            (self.root / name / "config.json").write_text(json.dumps({
                "schema_version": 1, "kind": "agent-config", "name": name, "user": name, "model": "openai/gpt", "shell_access": True}))
        (self.root / "agents.json").write_text(json.dumps({name: str(self.root / name) for name in self.agents()}))
        self.configuration = type("Configuration", (), {
            "SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET": str(self.root / "manager.sock"),
            "USER_GROUP": grp.getgrgid(os.getgid()).gr_name,
            "MAX_MESSAGE_BYTES_BASE": "1024", "MAX_MESSAGE_BYTES_MULTIPLIER": "1024",
            "INSTALLED_AGENTS_LIST_PATH": str(self.root / "agents.json"), "AGENT_CONFIG_FILE": "config.json",
            "AGENTS_SHELL_PATH": "/bin/sh",
        })()
        self.turns: list[str] = []
        self.changed = threading.Condition()
        self.release = threading.Event()
        for name, replacement in (("run_agent", self.turn), ("auth_status", self.auth)):
            patcher = patch.object(OpenClawFacade, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        runtime = Runtime(self.configuration, Application(self.configuration))
        thread = threading.Thread(target=runtime.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 5
        while not (self.root / "manager.sock").exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        self.addCleanup(thread.join, 5)
        self.addCleanup(runtime.stop)
        self.callers = ThreadPoolExecutor(40)
        self.addCleanup(self.callers.shutdown)
        self.addCleanup(self.release.set)

    def agents(self) -> tuple[str, ...]:
        return AGENTS

    def turn(self, name: str, message: str, *_args, **_kwargs) -> str:
        with self.changed:
            self.turns.append(name)
            self.changed.notify_all()
        self.release.wait(10)
        return f"{name}: {message}"

    @staticmethod
    def auth(*_args) -> dict:
        return {"model": "openai/gpt", "ready": True, "profiles": []}

    def call(self, command: str, **flags) -> dict:
        return AppService(self.configuration).exec(command, flags)

    def start_turn(self, name: str):
        future = self.callers.submit(self.call, "run", name=name, message="hej")
        with self.changed:
            self.assertTrue(self.changed.wait_for(lambda: name in self.turns, 5), f"the turn of {name} did not start")
        return future


class ConcurrentAgentsTests(ConcurrentAgentsCase):
    def test_agents_work_together_and_each_gets_its_own_answer(self) -> None:
        turns = {name: self.start_turn(name) for name in AGENTS}
        self.assertFalse(any(turn.done() for turn in turns.values()))
        self.release.set()
        for name, turn in turns.items():
            self.assertEqual((turn.result(5)["status"], turn.result()["message"]), (True, f"{name}: hej"))

    def test_the_login_of_a_working_agent_can_be_checked(self) -> None:
        turn = self.start_turn("mimir")
        self.assertIs(self.call("login_status", name="mimir")["status"], True)
        self.assertFalse(turn.done())

    def test_a_working_agent_refuses_a_second_turn_and_its_removal(self) -> None:
        turn = self.start_turn("mimir")
        with patch.object(RemovingService, "remove", side_effect=AssertionError("removed")):
            for command in ("run", "delete", "apply_shell"):
                answer = self.call(command, name="mimir", message="hej")
                self.assertIs(answer["status"], False)
                self.assertIn("mimir jest zajęty", answer["message"])
                self.assertEqual(answer["result"]["details"]["status"], "agent_busy")
        self.release.set()
        self.assertIs(turn.result(5)["status"], True)
        self.assertIs(self.call("run", name="mimir", message="hej")["status"], True)
        self.assertEqual(self.turns, ["mimir", "mimir"])

    def test_a_change_of_one_agent_goes_on_during_the_turn_of_another(self) -> None:
        turn = self.start_turn("mimir")
        with patch.object(ShellService, "apply_shell", return_value=True) as apply:
            self.assertIs(self.call("apply_shell", name="sindri")["status"], True)
        apply.assert_called_once()
        self.assertFalse(turn.done())

    def test_an_installation_over_a_working_agent_is_refused_before_any_change(self) -> None:
        self.start_turn("mimir")
        before = sorted(path.name for path in self.root.iterdir())
        with patch.object(RemovingService, "cleanup", side_effect=AssertionError("cleaned up")):
            answer = self.call("install", path=str(self.root / "mimir"), force=True)
        self.assertIs(answer["status"], False)
        self.assertEqual(answer["result"]["details"]["status"], "agent_busy")
        self.assertIn("mimir jest zajęty", answer["message"])
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), before)


class FullHouseTests(ConcurrentAgentsCase):
    def agents(self) -> tuple[str, ...]:
        return tuple(f"agent{number}" for number in range(ActivityService.MAX_TURNS + 1))

    def test_with_all_turns_taken_the_next_is_refused_and_short_requests_still_answer(self) -> None:
        *working, last = self.agents()
        for name in working:
            self.start_turn(name)
        refused = self.call("run", name=last, message="hej")
        self.assertIs(refused["status"], False)
        self.assertIn(str(ActivityService.MAX_TURNS), refused["message"])
        self.assertIs(self.call("login_status", name=last)["status"], True)


if __name__ == "__main__":
    unittest.main()
