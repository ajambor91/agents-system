"""The shared runtime serves other requests while one module works for minutes."""
from __future__ import annotations

from pathlib import Path
import sys
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from _runtime.app.instance_manager import InstanceManager  # noqa: E402
from _runtime.app.runtime_dispatcher import RuntimeDispatcher  # noqa: E402
from agents_manager_runtime.app.services import ActivityService  # noqa: E402
from lib.runtime import Request, RuntimeDispatchError  # noqa: E402


class Module:
    value = 3

    def __init__(self) -> None:
        self.working = threading.Semaphore(0)
        self.release = threading.Event()

    def work(self) -> str:
        self.working.release()
        self.release.wait(10)
        return "worked"

    def help(self) -> str:
        return "help"

    def fail(self) -> None:
        raise ValueError("boom")


def request(module: object, method: str, **kwargs) -> Request:
    return Request({"operation": "x", "request_id": "x", "payload": {"module_name": module, "method": method, "kwargs": kwargs}})


class MainRuntimeConcurrencyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = Module()
        instances = InstanceManager()
        instances.register("agents_system", Module, self.module)
        instances.register("other", Module, Module())
        instances.register("secret_block", Module, Module())
        self.dispatcher = RuntimeDispatcher(instances)
        self.addCleanup(self.dispatcher.shutdown)
        self.addCleanup(self.module.release.set)

    def test_help_answers_while_every_admitted_turn_runs(self) -> None:
        results: list[str] = []
        turns = [threading.Thread(target=lambda: results.append(self.dispatcher.dispatch(request("agents_system", "work"))))
                 for _ in range(ActivityService.MAX_TURNS)]
        for turn in turns:
            turn.start()
        for _ in turns:
            self.assertTrue(self.module.working.acquire(timeout=5), "the turns run one after another")
        self.assertEqual(self.dispatcher.dispatch(request("agents_system", "help")), "help")
        self.assertEqual(self.dispatcher.dispatch(request("other", "help")), "help")
        self.assertEqual(results, [])
        self.module.release.set()
        for turn in turns:
            turn.join(5)
        self.assertEqual(results, ["worked"] * len(turns))

    def test_what_is_not_public_is_refused_with_its_code(self) -> None:
        for module, method, code in ((None, "help", "INVALID_SERVICE"), ("missing", "help", "INSTANCE_NOT_FOUND"),
                                     ("secret_block", "help", "SERVICE_BLOCKED"), ("other", "_hidden", "METHOD_NOT_FOUND"),
                                     ("other", "nothing", "METHOD_NOT_FOUND"), ("other", "value", "NOT_CALLABLE"),
                                     ("other", "fail", "ACTION_FAILED")):
            with self.subTest(module=module, method=method), self.assertRaises(RuntimeDispatchError) as raised:
                self.dispatcher.dispatch(request(module, method))
            self.assertEqual(raised.exception.code, code)


if __name__ == "__main__":
    unittest.main()
