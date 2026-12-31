"""Level 2: state shared by the threads of the manager runtime, under pressure."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager_runtime.app.agent import AgentOpenclaw
from agents_manager_runtime.app.exceptions import AgentBusyError
from agents_manager_runtime.app.ports import PendingLogin
from agents_manager_runtime.app.services import ActivityService, LoginService
from lib.json_loader import JsonLoader

CONFIG = {"schema_version": 1, "kind": "agent-config", "name": "mimir", "user": "mimir", "model": "openai/gpt"}


class ConcurrentStateTests(unittest.TestCase):
    def setUp(self) -> None:
        interval = sys.getswitchinterval()
        self.addCleanup(sys.setswitchinterval, interval)
        sys.setswitchinterval(1e-6)  # the threads change places as often as possible

    @staticmethod
    def together(work, times: int, threads: int = 16) -> list:
        with ThreadPoolExecutor(threads) as pool:
            return [future.result() for future in [pool.submit(work, number) for number in range(times)]]

    def test_agents_are_created_in_many_threads(self) -> None:
        agents = self.together(lambda number: AgentOpenclaw.create("/agents/mimir", {**CONFIG, "name": f"a{number}"}), 3000)
        self.assertEqual([agent.get_agent_name() for agent in agents], [f"a{number}" for number in range(3000)])
        with self.assertRaises(TypeError):
            AgentOpenclaw("/agents/mimir", CONFIG)

    def test_two_changes_are_never_inside_together(self) -> None:
        activity, inside, most, lock = ActivityService(), [], [], threading.Lock()

        def change(number: int) -> bool:
            try:
                with activity.change("zmiana", f"a{number}"):
                    with lock:
                        inside.append(number)
                        most.append(len(inside))
                    with lock:
                        inside.remove(number)
                return True
            except AgentBusyError:
                return False

        self.assertIn(True, self.together(change, 2000))
        self.assertEqual(max(most), 1)

    def test_one_login_is_started_for_requests_that_come_together(self) -> None:
        started: list[MagicMock] = []
        everyone = threading.Barrier(12)

        def start(*_arguments) -> MagicMock:
            started.append(MagicMock(state=PendingLogin.WAITING))
            return started[-1]

        service = LoginService(agents_runtime=MagicMock(start_login=start), app_data=MagicMock())

        def ask(_number: int) -> object:
            everyone.wait(5)
            return service._waiting_or_started("mimir", "openai")

        self.assertEqual(len(set(map(id, self.together(ask, 12)))), 1)
        self.assertEqual(len(started), 1)

    def test_a_file_replaced_all_the_time_is_always_whole(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "agents.json"
            JsonLoader.save_file({"agents": []}, path)

            def use(number: int) -> None:
                if number % 4 == 0:
                    JsonLoader.save_file({"agents": ["x" * 50] * number}, path)
                else:
                    self.assertIn("agents", json.loads(path.read_text()))

            self.together(use, 400)
            self.assertEqual([item.name for item in Path(directory).iterdir()], ["agents.json"])


if __name__ == "__main__":
    unittest.main()
