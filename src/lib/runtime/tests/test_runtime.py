"""lib.runtime: socket lifecycle, permissions, request ids and the application dispatcher."""
from __future__ import annotations

import grp
import json
import os
from pathlib import Path
import socket
import stat
import sys
import tempfile
import threading
import time
import unittest

SRC = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SRC))

from lib.runtime import ApplicationDispatcher, PeerCredentials, Request, Runtime, RuntimeDispatchError, RuntimeSettings


class Application:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def echo(self, **kwargs):
        self.calls.append(("echo", kwargs))
        return kwargs

    def fail(self):
        raise ValueError("boom")

    def whoami(self, _runtime=None, **kwargs):
        return {"runtime": _runtime, "kwargs": kwargs}

    def wait(self, event_name: str):
        EVENTS[event_name].wait(5)
        return event_name

    def unserializable(self):
        return {"details": ValueError("raw exception")}

    def _private(self):
        return "secret"


EVENTS: dict[str, threading.Event] = {}


def request(method: str, **kwargs) -> Request:
    return Request({"operation": method, "request_id": "r1", "payload": {"method": method, "kwargs": kwargs}})


class ApplicationDispatcherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = Application()
        self.dispatcher = ApplicationDispatcher(self.app)
        self.addCleanup(self.dispatcher.shutdown)

    def test_calls_public_method_with_kwargs(self) -> None:
        self.assertEqual(self.dispatcher.dispatch(request("echo", a=1)), {"a": 1})

    def test_private_and_missing_methods_are_not_found(self) -> None:
        for method in ("_private", "__init__", "missing"):
            with self.subTest(method=method), self.assertRaises(RuntimeDispatchError) as raised:
                self.dispatcher.dispatch(request(method))
            self.assertEqual(raised.exception.code, "METHOD_NOT_FOUND")

    def test_failure_is_reported_with_details(self) -> None:
        with self.assertRaises(RuntimeDispatchError) as raised:
            self.dispatcher.dispatch(request("fail"))
        self.assertEqual(raised.exception.code, "ACTION_FAILED")
        self.assertEqual(raised.exception.details, {"exception": "ValueError", "message": "boom"})

    def test_client_runtime_kwarg_is_dropped(self) -> None:
        result = self.dispatcher.dispatch(request("whoami", _runtime={"peer": {"uid": 0}}, a=1))
        self.assertEqual(result, {"runtime": None, "kwargs": {"a": 1}})


class RuntimeContextTests(unittest.TestCase):
    def test_runtime_context_carries_the_bound_peer_not_the_client_value(self) -> None:
        dispatcher = ApplicationDispatcher(Application(), runtime_context=True)
        self.addCleanup(dispatcher.shutdown)
        forged = request("whoami", _runtime={"peer": {"pid": 1, "uid": 0, "gid": 0}})
        forged.bind_peer(PeerCredentials(pid=10, uid=1000, gid=1000))
        result = dispatcher.dispatch(forged)
        self.assertEqual(result["runtime"], {"peer": {"pid": 10, "uid": 1000, "gid": 1000}})
        unbound = dispatcher.dispatch(request("whoami"))
        self.assertEqual(unbound["runtime"], {"peer": None})

    def test_max_workers_runs_requests_concurrently(self) -> None:
        dispatcher = ApplicationDispatcher(Application(), max_workers=2)
        self.addCleanup(dispatcher.shutdown)
        EVENTS["slow"] = threading.Event()
        slow = threading.Thread(target=dispatcher.dispatch, args=(request("wait", event_name="slow"),))
        slow.start()
        self.assertEqual(dispatcher.dispatch(request("echo", a=1)), {"a": 1})
        EVENTS["slow"].set()
        slow.join(5)

    def test_max_workers_must_be_positive(self) -> None:
        with self.assertRaises(ValueError):
            ApplicationDispatcher(Application(), max_workers=0)


class RuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.socket_path = Path(self.tmp.name) / "run" / "app.sock"
        self.started = threading.Event()
        group = grp.getgrgid(os.getgid()).gr_name
        self.runtime = Runtime.for_application(
            Application(), RuntimeSettings(self.socket_path, socket_group=group), on_started=self.started.set,
        )
        self.thread = threading.Thread(target=self.runtime.run, daemon=True)
        self.thread.start()
        self.assertTrue(self.started.wait(5), "runtime did not start")

    def tearDown(self) -> None:
        self.runtime.stop()
        self.thread.join(5)
        self.assertFalse(self.socket_path.exists(), "socket must be removed on stop")

    def call(self, body: dict) -> dict:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(5)
            client.connect(str(self.socket_path))
            client.sendall((json.dumps(body) + "\n").encode())
            return json.loads(client.makefile("rb").readline())

    def test_socket_has_group_and_mode(self) -> None:
        info = self.socket_path.stat()
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o660)
        self.assertEqual(info.st_gid, os.getgid())

    def test_success_and_failure_keep_request_id(self) -> None:
        ok = self.call({"operation": "echo", "request_id": "a", "payload": {"method": "echo", "kwargs": {"x": 1}}})
        self.assertEqual((ok["request_id"], ok["successful"], ok["result"]), ("a", True, {"x": 1}))
        failed = self.call({"operation": "fail", "request_id": "b", "payload": {"method": "fail", "kwargs": {}}})
        self.assertEqual((failed["request_id"], failed["successful"]), ("b", False))
        self.assertEqual(failed["error"]["code"], "ACTION_FAILED")

    def test_unserializable_result_is_answered_with_an_error(self) -> None:
        response = self.call({"operation": "u", "request_id": "u1", "payload": {"method": "unserializable", "kwargs": {}}})
        self.assertEqual((response["request_id"], response["successful"]), ("u1", False))
        self.assertEqual(response["error"]["code"], "INVALID_RESPONSE")
        self.assertIn("not JSON serializable", response["error"]["message"])
        after = self.call({"operation": "echo", "request_id": "u2", "payload": {"method": "echo", "kwargs": {"y": 2}}})
        self.assertEqual(after["result"], {"y": 2})

    def test_invalid_request_is_a_protocol_error(self) -> None:
        response = self.call({"operation": "x", "request_id": "c", "payload": {"kwargs": {}}})
        self.assertFalse(response["successful"])
        self.assertEqual(response["error"]["code"], "INVALID_REQUEST")

    def test_peer_credentials_come_from_the_kernel(self) -> None:
        dispatcher_runtime = Runtime.for_application(
            Application(), RuntimeSettings(Path(self.tmp.name) / "run" / "ctx.sock"), runtime_context=True,
        )
        thread = threading.Thread(target=dispatcher_runtime.run, daemon=True)
        thread.start()
        path = Path(self.tmp.name) / "run" / "ctx.sock"
        deadline = time.monotonic() + 5
        while not path.exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(5)
                client.connect(str(path))
                body = {"operation": "whoami", "request_id": "p", "payload": {
                    "method": "whoami", "kwargs": {"_runtime": {"peer": {"uid": 0}}}}}
                client.sendall((json.dumps(body) + "\n").encode())
                response = json.loads(client.makefile("rb").readline())
        finally:
            dispatcher_runtime.stop()
            thread.join(5)
        self.assertTrue(response["successful"], response)
        self.assertEqual(response["result"]["runtime"]["peer"], {"pid": os.getpid(), "uid": os.getuid(), "gid": os.getgid()})

    def test_second_runtime_on_the_same_socket_is_refused(self) -> None:
        other = Runtime.for_application(Application(), RuntimeSettings(self.socket_path))
        with self.assertRaises(FileExistsError):
            other.run()


class DeadSocketTests(unittest.TestCase):
    """A killed process leaves its socket; systemd starts the next one."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name, "runtime.sock")
        self.started = threading.Event()
        self.runtime = Runtime.for_application(Application(), RuntimeSettings(self.path), on_started=self.started.set)

    def test_the_socket_of_a_dead_process_is_replaced(self) -> None:
        with socket.socket(socket.AF_UNIX) as dead:
            dead.bind(str(self.path))
            dead.listen()
        self.assertTrue(stat.S_ISSOCK(self.path.lstat().st_mode))
        thread = threading.Thread(target=self.runtime.run)
        with self.assertLogs("lib.runtime.runtime", "WARNING") as logs:
            thread.start()
            self.assertTrue(self.started.wait(5))
        self.assertIn(f"Deleting the socket of a dead runtime: socket={self.path}", logs.output[-1])
        with socket.socket(socket.AF_UNIX) as client:
            client.connect(str(self.path))
        self.runtime.stop()
        thread.join(5)
        self.assertFalse(self.path.exists())

    def test_anything_that_is_not_a_dead_socket_stays(self) -> None:
        target = self.path.with_name("target")
        target.write_text("kept")
        for make in (lambda: self.path.write_text("file"), lambda: self.path.symlink_to(target), lambda: self.path.symlink_to("missing")):
            make()
            with self.subTest(path=self.path.lstat()), self.assertRaises(FileExistsError):
                self.runtime.run()
            self.path.unlink()
        self.assertEqual(target.read_text(), "kept")


class RuntimeSettingsTests(unittest.TestCase):
    def test_from_configuration(self) -> None:
        class Configuration:
            SOME_SOCKET = "/run/x.sock"
            USER_GROUP = "user-system"
            MAX_MESSAGE_BYTES_BASE = "1024"
            MAX_MESSAGE_BYTES_MULTIPLIER = "2"

        settings = RuntimeSettings.from_configuration(Configuration(), "SOME_SOCKET", share_with_user_group=True)
        self.assertEqual(settings, RuntimeSettings(Path("/run/x.sock"), "user-system", 0o660, 2048))
        self.assertIsNone(RuntimeSettings.from_configuration(Configuration(), "SOME_SOCKET").socket_group)

    def test_for_runtime_passes_the_socket_mode(self) -> None:
        class Configuration:
            SYSTEM_SHELL_RUNTIME_SOCKET = "/run/shell.sock"
            USER_GROUP = "user-system"
            MAX_MESSAGE_BYTES_BASE = "1024"
            MAX_MESSAGE_BYTES_MULTIPLIER = "1"

        settings = RuntimeSettings.for_runtime(Configuration(), "agents_shell", socket_mode=0o666)
        self.assertEqual(settings, RuntimeSettings(Path("/run/shell.sock"), None, 0o666, 1024))


if __name__ == "__main__":
    unittest.main()
