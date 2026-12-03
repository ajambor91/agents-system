"""Failed runtime actions are answered with the request id, so clients see the real error."""
from __future__ import annotations

import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from _runtime.app.exceptions import RuntimeDispatchError
from _runtime.app.runtime_server import RuntimeServer


class FailingRuntime:
    def __init__(self, exception: Exception) -> None:
        self.exception = exception

    def dispatch(self, request):
        raise self.exception


class RuntimeErrorResponseTests(unittest.TestCase):
    def _call(self, exception: Exception) -> dict:
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "runtime.sock")
            server = RuntimeServer(path, FailingRuntime(exception))
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                    client.settimeout(5)
                    client.connect(path)
                    request = {"operation": "call", "request_id": "req-1",
                               "payload": {"module_name": "m", "method": "help", "kwargs": {}}}
                    client.sendall((json.dumps(request) + "\n").encode())
                    return json.loads(client.makefile("rb").readline())
            finally:
                server.shutdown()
                server.server_close()

    def test_dispatch_error_keeps_request_id_code_and_details(self) -> None:
        response = self._call(RuntimeDispatchError(
            "ACTION_FAILED", "Action failed: m.help",
            details={"exception": "KeyError", "message": "'m'"},
        ))
        self.assertEqual(response["request_id"], "req-1")
        self.assertFalse(response["successful"])
        self.assertEqual(response["error"]["code"], "ACTION_FAILED")
        self.assertEqual(response["error"]["details"]["exception"], "KeyError")

    def test_unexpected_error_keeps_request_id(self) -> None:
        response = self._call(ValueError("boom"))
        self.assertEqual(response["request_id"], "req-1")
        self.assertEqual(response["error"], {"code": "INTERNAL_ERROR", "message": "boom"})


if __name__ == "__main__":
    unittest.main()
