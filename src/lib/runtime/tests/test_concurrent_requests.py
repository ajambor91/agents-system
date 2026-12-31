"""lib.runtime with several callers: who waits, who is dropped and what a stop does to them."""
from __future__ import annotations

import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest

SRC = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SRC))

from lib.runtime import Request, RequestExecutor, Runtime, RuntimeDispatchError, RuntimeSettings


class Application:
    def __init__(self) -> None:
        self.started: list[str] = []
        self.finished: list[str] = []
        self.busy = threading.Event()
        self.release = threading.Event()

    def hold(self, name: str) -> str:
        self.started.append(name)
        self.busy.set()
        self.release.wait(10)
        self.finished.append(name)
        return name

    def echo(self, name: str) -> str:
        self.started.append(name)
        return name


class RuntimeCase(unittest.TestCase):
    WORKERS = 1

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "app.sock"
        self.app = Application()
        started = threading.Event()
        self.runtime = Runtime.for_application(self.app, RuntimeSettings(self.path), on_started=started.set,
                                               max_workers=self.WORKERS)
        self.thread = threading.Thread(target=self.runtime.run, daemon=True)
        self.thread.start()
        self.assertTrue(started.wait(5))
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.runtime.stop)
        self.addCleanup(self.app.release.set)

    def send(self, method: str, name: str) -> socket.socket:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(client.close)
        client.settimeout(5)
        client.connect(str(self.path))
        client.sendall((json.dumps({"operation": method, "request_id": name,
                                    "payload": {"method": method, "kwargs": {"name": name}}}) + "\n").encode())
        return client

    @staticmethod
    def answer(client: socket.socket) -> dict:
        return json.loads(client.makefile("rb").readline())

    def hold(self, name: str = "first") -> socket.socket:
        client = self.send("hold", name)
        self.assertTrue(self.app.busy.wait(5))
        return client


class OneWorkerTests(RuntimeCase):
    def test_a_request_of_a_caller_that_hung_up_never_starts(self) -> None:
        first = self.hold()
        gone, patient = self.send("echo", "gone"), self.send("echo", "patient")
        time.sleep(0.1)  # both wait for the only worker
        with self.assertLogs("lib.runtime", "WARNING") as logs:
            gone.close()
            self.app.release.set()
            self.assertEqual(self.answer(first)["result"], "first")
            self.assertEqual(self.answer(patient)["result"], "patient")
            time.sleep(0.1)  # the refusal for the one that is gone cannot be delivered
        self.assertEqual([record.exc_info for record in logs.records if record.exc_info], [], "nothing is broken")
        self.assertEqual(self.app.started, ["first", "patient"])

    def test_a_caller_that_only_stopped_sending_gets_its_answer(self) -> None:
        self.hold()
        client = self.send("echo", "half")
        client.shutdown(socket.SHUT_WR)
        time.sleep(0.1)
        self.app.release.set()
        self.assertEqual(self.answer(client)["result"], "half")

    def test_started_work_ends_even_when_its_caller_hangs_up(self) -> None:
        self.hold().close()
        time.sleep(0.1)
        self.app.release.set()
        self.assertEqual(self.answer(self.send("echo", "next"))["result"], "next")
        self.assertEqual(self.app.finished, ["first"])

    def test_a_stop_lets_started_work_end_and_refuses_the_waiting(self) -> None:
        first, waiting = self.hold(), self.send("echo", "waiting")
        time.sleep(0.1)
        self.runtime.stop()
        self.assertEqual(self.answer(waiting)["error"]["code"], "RUNTIME_STOPPING")
        self.assertTrue(self.thread.is_alive(), "the started work still runs")
        self.app.release.set()
        self.assertEqual(self.answer(first)["result"], "first")
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())
        self.assertEqual(self.app.started, ["first"])


class ManyWorkersTests(RuntimeCase):
    WORKERS = 2

    def test_a_long_request_does_not_stop_a_short_one(self) -> None:
        first = self.hold()
        self.assertEqual(self.answer(self.send("echo", "short"))["result"], "short")
        self.assertEqual(self.app.finished, [])
        self.app.release.set()
        self.assertEqual(self.answer(first)["result"], "first")

    def test_a_crowd_that_connects_at_once_is_served(self) -> None:
        clients = [self.send("echo", str(number)) for number in range(60)]
        self.assertEqual([self.answer(client)["result"] for client in clients], [str(number) for number in range(60)])


class RequestExecutorTests(unittest.TestCase):
    REQUEST = Request({"operation": "x", "request_id": "x", "payload": {"method": "x"}})

    def test_after_the_stop_nothing_starts(self) -> None:
        executor = RequestExecutor(max_workers=1, thread_name="test")
        executor.shutdown()
        with self.assertRaises(RuntimeDispatchError) as raised:
            executor.execute(self.REQUEST, "x", lambda: self.fail("started"), {})
        self.assertEqual(raised.exception.code, "RUNTIME_STOPPING")

    def test_a_request_without_a_connection_is_never_taken_for_abandoned(self) -> None:
        self.assertFalse(self.REQUEST.caller_gone)


if __name__ == "__main__":
    unittest.main()
