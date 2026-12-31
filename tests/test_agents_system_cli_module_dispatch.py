"""Where a command runs: in the runtime, in the module's own runtime, or locally."""
from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from lib.unix_socket.exceptions import UnixSocketConnectionException, UnixSocketTimeoutException
from tests.console_case import ConsoleCase

DISPATCHER = "agents_system_cli.app.services.module_dispatcher"


class MainRuntimeTests(ConsoleCase):
    def test_without_a_runtime_the_module_runs_locally_once_loaded(self) -> None:
        self.assertEqual(self.run_json("demo", "check-new", "-n", "a")[0], 0)
        self.assertEqual(self.run_json("demo", "check-new", "-n", "b")[0], 0)
        module = self.console.dispatcher.loader.load(self.console.catalog.modules["example"])
        self.assertIs(module.configuration, self.configuration)
        self.assertEqual(module.calls, 2, "one instance serves both commands")

    def test_the_runtime_gets_module_method_flags_and_the_command_timeout(self) -> None:
        socket = self.connect_runtime(result={"done": True})
        self.assertEqual(self.run_json("demo", "check-new", "-n", "a", "--force"), (0, {"done": True}))
        socket.send.assert_called_once_with("agents_system", "execute", timeout=42, kwargs={
            "module_name": "example", "method_name": "inspect",
            "flags": {"name": "a", "force": True, "count": 1, "json": False},
        })
        self.console.dispatcher.loader.load.assert_not_called()

    def test_a_command_without_a_timeout_keeps_the_default_of_the_socket(self) -> None:
        socket = self.connect_runtime()
        self.run_json("demo", "start", "--run")
        self.assertNotIn("timeout", socket.send.call_args.kwargs)

    def test_a_failed_request_is_never_repeated_locally(self) -> None:
        # The runtime may have done the work already: a repeat could do it twice.
        for failure in (UnixSocketConnectionException("lost"), UnixSocketTimeoutException("slow")):
            with self.subTest(failure=type(failure).__name__):
                socket = self.connect_runtime()
                socket.send.side_effect = failure
                self.assertEqual(self.run_json("demo", "check-new", "-n", "a")[0], 1)
                self.assertEqual(socket.send.call_count, 1)
                self.console.dispatcher.loader.load.assert_not_called()

    def test_an_error_of_the_runtime_is_shown_and_not_repeated_locally(self) -> None:
        self.connect_runtime(successful=False, error={"code": "INTERNAL", "message": "disk full"})
        code, answer = self.run_json("demo", "check-new", "-n", "a")
        self.assertEqual(code, 1)
        self.assertIn("disk full", answer["error"])
        self.console.dispatcher.loader.load.assert_not_called()


class ModuleRuntimeTests(ConsoleCase):
    """Modules with a runtime of their own, such as agents_data_backend (root)."""

    def setUp(self) -> None:
        super().setUp()
        self.module = self.console.catalog.modules["example"]
        self.module.runtime = ["agents_data_backend"]
        type(self.configuration).SYSTEM_DOCKER_RUNTIME_SOCKET = str(self.root / "docker.sock")
        builder = patch(f"{DISPATCHER}.SocketClientBuilder")
        self.client = builder.start().return_value.create.return_value.get.return_value
        self.addCleanup(builder.stop)

    def test_the_command_goes_to_that_runtime_and_the_connection_is_closed(self) -> None:
        self.client.send.return_value = Mock(successful=True, result="ok")
        self.assertEqual(self.run_json("demo", "check-new", "-n", "a"), (0, "ok"))
        self.assertEqual(self.client.send.call_args.kwargs["timeout"], 42)
        self.client.close.assert_called_once_with()

    def test_only_a_runtime_that_does_not_listen_allows_the_local_run(self) -> None:
        for cause, code in ((FileNotFoundError(), 0), (ConnectionRefusedError(), 0), (PermissionError("denied"), 1)):
            with self.subTest(cause=type(cause).__name__):
                error = UnixSocketConnectionException("cannot connect")
                error.__cause__ = cause
                self.client.connect.side_effect = error
                self.assertEqual(self.run_json("demo", "check-new", "-n", "a")[0], code)
        self.client.send.assert_not_called()

    def test_a_lost_answer_closes_the_connection_and_is_not_repeated(self) -> None:
        self.client.send.side_effect = UnixSocketConnectionException("lost")
        self.console.dispatcher.loader = Mock()
        self.assertEqual(self.run_json("demo", "check-new", "-n", "a")[0], 1)
        self.client.close.assert_called_once_with()
        self.console.dispatcher.loader.load.assert_not_called()

    def test_an_unknown_runtime_name_is_an_error(self) -> None:
        self.module.runtime = ["somewhere"]
        self.assertIn("Nieznany runtime modułu: somewhere", self.run_json("demo", "check-new", "-n", "a")[1]["error"])


if __name__ == "__main__":
    unittest.main()
