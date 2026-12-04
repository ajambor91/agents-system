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

from lib.runtime import ApplicationDispatcher, Request, Runtime, RuntimeDispatchError, RuntimeSettings


class Application:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def echo(self, **kwargs):
        self.calls.append(("echo", kwargs))
        return kwargs

    def fail(self):
        raise ValueError("boom")

    def _private(self):
        return "secret"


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

    def test_invalid_request_is_a_protocol_error(self) -> None:
        response = self.call({"operation": "x", "request_id": "c", "payload": {"kwargs": {}}})
        self.assertFalse(response["successful"])
        self.assertEqual(response["error"]["code"], "INVALID_REQUEST")

    def test_second_runtime_on_the_same_socket_is_refused(self) -> None:
        other = Runtime.for_application(Application(), RuntimeSettings(self.socket_path))
        with self.assertRaises(FileExistsError):
            other.run()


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


if __name__ == "__main__":
    unittest.main()
