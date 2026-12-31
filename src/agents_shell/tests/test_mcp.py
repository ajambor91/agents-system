"""agents-shell-mcp: the MCP protocol and a real round trip through the client and the runtime."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_shell.mcp import agents_shell_mcp as mcp
from agents_shell.tests.test_client import CLIENT, ClientRoundTripTests, DenyAll

SERVER = SRC / "agents_shell/mcp/agents_shell_mcp.py"


class ProtocolTests(unittest.TestCase):
    def test_initialize_negotiates_a_known_version(self) -> None:
        for requested, expected in (("2025-03-26", "2025-03-26"), ("1999-01-01", mcp.PROTOCOL_VERSIONS[0])):
            with self.subTest(requested):
                result = mcp.respond({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                      "params": {"protocolVersion": requested}})["result"]
                self.assertEqual(result["protocolVersion"], expected)
                self.assertIn("tools", result["capabilities"])

    def test_tools_list_has_only_shell_exec(self) -> None:
        tools = mcp.respond({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
        self.assertEqual([tool["name"] for tool in tools], ["shell_exec"])
        self.assertEqual(tools[0]["inputSchema"]["required"], ["command"])

    def test_notifications_get_no_answer(self) -> None:
        self.assertIsNone(mcp.respond({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_protocol_errors(self) -> None:
        cases = (
            ({"jsonrpc": "2.0", "id": 3, "method": "resources/list"}, mcp.METHOD_NOT_FOUND),
            ({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "exec"}}, mcp.INVALID_PARAMS),
            ({"id": 5, "method": "ping"}, mcp.INVALID_REQUEST),
        )
        for message, code in cases:
            with self.subTest(message):
                self.assertEqual(mcp.respond(message)["error"]["code"], code)

    def test_invalid_arguments_are_tool_errors(self) -> None:
        for arguments in ({}, {"command": ""}, {"command": "id", "cwd": "relative"},
                          {"command": "id", "timeout_seconds": 0}, {"command": "id", "timeout_seconds": True},
                          {"command": "id", "extra": 1}, {"command": "id", "cwd": "/nonexistent-dir"}):
            with self.subTest(arguments):
                result = mcp.shell_exec(arguments)
                self.assertTrue(result["isError"])
                self.assertIn("Invalid arguments", result["content"][0]["text"])

    def test_client_path_is_a_render_placeholder(self) -> None:
        self.assertEqual(mcp.CLIENT_PATH, "{{AGENTS_SHELL_PATH}}")


class McpRoundTripTests(ClientRoundTripTests):
    """The server as a process, talking to the real client and runtime."""

    def session(self, *messages: dict, **environment: str) -> list[dict]:
        env = {"PATH": os.defpath, "AGENTS_SHELL_SOCKET": str(self.socket_path),
               "AGENTS_SHELL_CLIENT": str(CLIENT), **environment}
        stdin = "".join(json.dumps(message) + "\n" for message in messages) + "not json\n"
        result = subprocess.run([sys.executable, "-I", str(SERVER)], input=stdin, capture_output=True,
                                text=True, env=env, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def call(self, arguments: dict, **environment: str) -> dict:
        responses = self.session(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "shell_exec", "arguments": arguments}},
            **environment,
        )
        self.assertEqual([response.get("id") for response in responses], [1, 2, None])
        self.assertEqual(responses[-1]["error"]["code"], mcp.PARSE_ERROR)
        return responses[1]["result"]

    def test_command_output_and_exit_status(self) -> None:
        result = self.call({"command": "echo out; echo err >&2; exit 3"})
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"], {"exit_code": 3, "stdout": "out\n", "stderr": "err\n"})

    def test_runs_in_the_requested_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = self.call({"command": "pwd", "cwd": directory})
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"]["stdout"].strip(), os.path.realpath(directory))

    def test_calls_share_a_session_until_a_new_one_is_asked_for(self) -> None:
        def call(number: int, **arguments) -> dict:
            return {"jsonrpc": "2.0", "id": number, "method": "tools/call",
                    "params": {"name": "shell_exec", "arguments": arguments}}
        show = 'echo "[$FOO] $PWD"'
        responses = self.session(
            call(1, command="export FOO=bar; cd /tmp"),
            call(2, command=show),
            call(3, command=show, cwd="/usr"),
            call(4, command=show),
            call(5, command=show, new_session=True),
        )
        home = os.path.expanduser("~")
        self.assertEqual([r["result"]["structuredContent"]["stdout"] for r in responses[1:5]],
                         ["[bar] /tmp\n", "[bar] /usr\n", "[bar] /usr\n", f"[] {home}\n"])

    def test_timeout_is_reported(self) -> None:
        result = self.call({"command": "sleep 30", "timeout_seconds": 1})
        self.assertEqual(result["structuredContent"]["exit_code"], 124)
        self.assertTrue(result["structuredContent"]["timed_out"])

    def test_busy_session_is_a_tool_error_with_its_reason(self) -> None:
        environment = {"AGENTS_SHELL_SOCKET": str(self.socket_path), "AGENTS_SHELL_CLIENT": str(CLIENT)}
        with patch.dict(os.environ, environment), patch.object(mcp, "SESSION", mcp.Session()):
            with self.occupied(mcp.SESSION.id):
                result = mcp.shell_exec({"command": "echo never"})
                self.assertTrue(result["isError"])
                self.assertIs(result["structuredContent"]["session_busy"], True)
                self.assertIn("was not started", result["content"][0]["text"])
                self.assertNotIn("denied", result["structuredContent"])
                fresh = mcp.shell_exec({"command": "echo fresh", "new_session": True})
                self.assertEqual(fresh["structuredContent"]["stdout"], "fresh\n")

    def test_command_that_exits_75_itself_is_not_a_busy_session(self) -> None:
        result = self.call({"command": "echo 'session_busy' >&2; exit 75"})
        self.assertEqual(result["structuredContent"], {"exit_code": 75, "stdout": "", "stderr": "session_busy\n"})

    def test_missing_client_is_a_tool_error(self) -> None:
        result = self.call({"command": "true"}, AGENTS_SHELL_CLIENT=str(Path(self.tmp.name) / "missing"))
        self.assertTrue(result["isError"])
        self.assertIn("could not be started", result["content"][0]["text"])

    test_busy_session_exits_75_and_runs_nothing = None
    test_login_flags_and_positional_arguments = None
    test_runs_in_the_client_working_directory = None
    test_timeout_exits_124 = None
    test_interactive_loop_keeps_cd_and_returns_the_last_status = None
    test_interactive_loop_keeps_exported_variables = None
    test_loops_do_not_share_a_session = None
    test_named_session_joins_separate_commands = None
    test_interactive_exit = None
    test_missing_runtime_exits_1_with_a_message = None
    test_invalid_timeout_is_a_usage_error = None


class DeniedMcpRoundTripTests(McpRoundTripTests):
    policy = DenyAll()

    def test_command_output_and_exit_status(self) -> None:
        result = self.call({"command": "echo out"})
        self.assertTrue(result["isError"])
        self.assertTrue(result["structuredContent"]["denied"])
        self.assertIn("deny-all", result["structuredContent"]["stderr"])

    test_busy_session_is_a_tool_error_with_its_reason = None
    test_command_that_exits_75_itself_is_not_a_busy_session = None
    test_runs_in_the_requested_directory = None
    test_calls_share_a_session_until_a_new_one_is_asked_for = None
    test_timeout_is_reported = None


if __name__ == "__main__":
    unittest.main()
