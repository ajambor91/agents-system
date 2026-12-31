#!/usr/bin/python3 -I
"""agents-shell-mcp: MCP adapter of agent accounts, a client of the agents_shell runtime.

An MCP server (stdio, JSON-RPC 2.0, one message per line) with one tool,
shell_exec. OpenClaw starts it per agent as
`sudo -n -u <agent> -- AGENTS_SHELL_MCP_PATH`, so it runs as the agent account.
Each call runs the installed agents-shell client (`agents-shell -c COMMAND`):
the runtime identifies the account by SO_PEERCRED, applies CommandPolicy, logs
the request and runs the command as that account. Nothing is executed here.

The calls of one adapter process share one shell session: the runtime keeps the
directory and exported variables between them. new_session starts a clean one.

Standalone on purpose (standard library only): it is installed root:root 0755
outside the application directory, which agent accounts cannot read. The
installer renders CLIENT_PATH; AGENTS_SHELL_CLIENT overrides it (tests, dev).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
import uuid
from typing import Any

CLIENT_PATH = "{{AGENTS_SHELL_PATH}}"
SERVER_NAME = "agents-shell"
SERVER_VERSION = "1.0.0"
TOOL_NAME = "shell_exec"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_TIMEOUT = 300
MAX_TIMEOUT = 3600
MAX_COMMAND_LENGTH = 64 * 1024
# The client exits 124 on timeout and 126 when the policy denies the command.
EXIT_TIMEOUT = 124
EXIT_DENIED = 126
# It exits 75 when the session is busy; the line on stderr tells that from a command that exits 75 itself.
EXIT_BUSY = 75
BUSY_MARK = "agents-shell: session_busy: "

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602

TOOL = {
    "name": TOOL_NAME,
    "title": "Run a shell command",
    "description": (
        "Run one command with /bin/bash as this agent's account through agents-shell. "
        "The working directory and exported variables are kept between calls; other shell state "
        "(functions, unexported variables, options) is not. Redirect the output of background jobs. "
        "stdin is empty; stdout and stderr are capped at 256 KiB each. The command may be "
        "denied by the shell policy (exit code 126); a timeout gives exit code 124. One command runs at a "
        "time: session_busy (exit code 75) means the previous one is still running and this one was not "
        "started; call again later, or with new_session."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "Shell command, e.g. `ls -la`."},
            "cwd": {"type": "string", "description": "Absolute directory to move to first; later calls start where the last one "
                                   "ended. The first call starts in the agent's home."},
            "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": MAX_TIMEOUT,
                                "description": f"Limit in seconds; default {DEFAULT_TIMEOUT}."},
            "new_session": {"type": "boolean",
                            "description": "Forget the kept directory and variables and start clean; default false."},
        },
        "required": ["command"],
        "additionalProperties": False,
    },
}


class Session:
    """The shell session of this adapter process."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.id = f"mcp-{uuid.uuid4().hex}"


SESSION = Session()


class ToolInputError(ValueError):
    """Arguments the tool rejects; reported to the model as a tool error."""


def client_path() -> str:
    return os.environ.get("AGENTS_SHELL_CLIENT") or CLIENT_PATH


def home_directory() -> str:
    return pwd.getpwuid(os.getuid()).pw_dir


def parse_arguments(arguments: Any) -> tuple[str, str | None, int, bool]:
    if not isinstance(arguments, dict):
        raise ToolInputError("arguments must be an object")
    unknown = set(arguments) - {"command", "cwd", "timeout_seconds", "new_session"}
    if unknown:
        raise ToolInputError(f"unknown arguments: {', '.join(sorted(unknown))}")
    command = arguments.get("command")
    if not isinstance(command, str) or not command.strip():
        raise ToolInputError("command must be a non-empty string")
    if len(command) > MAX_COMMAND_LENGTH or "\x00" in command:
        raise ToolInputError(f"command must be at most {MAX_COMMAND_LENGTH} characters without NUL")
    cwd = arguments.get("cwd") or None
    if cwd is not None:
        if not isinstance(cwd, str) or not cwd.startswith("/") or "\x00" in cwd:
            raise ToolInputError("cwd must be an absolute path")
        if not Path(cwd).is_dir():
            raise ToolInputError(f"cwd is not a directory: {cwd}")
    timeout = arguments.get("timeout_seconds", DEFAULT_TIMEOUT)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= MAX_TIMEOUT:
        raise ToolInputError(f"timeout_seconds must be an integer 1..{MAX_TIMEOUT}")
    new_session = arguments.get("new_session", False)
    if not isinstance(new_session, bool):
        raise ToolInputError("new_session must be a boolean")
    return command, cwd, timeout, new_session


def client_environment(timeout: int, cwd: str | None) -> dict[str, str]:
    environment = {"PATH": os.defpath, "HOME": home_directory(), "AGENTS_SHELL_TIMEOUT": str(timeout),
                   "AGENTS_SHELL_SESSION": SESSION.id}
    if cwd is not None:
        environment["AGENTS_SHELL_CWD"] = cwd
    if os.environ.get("AGENTS_SHELL_SOCKET"):
        environment["AGENTS_SHELL_SOCKET"] = os.environ["AGENTS_SHELL_SOCKET"]
    return environment


def shell_exec(arguments: Any) -> dict[str, Any]:
    """tools/call result for shell_exec; failures are tool errors, not protocol errors."""
    try:
        command, cwd, timeout, new_session = parse_arguments(arguments)
    except ToolInputError as error:
        return tool_result(f"Invalid arguments: {error}", is_error=True)
    if new_session:
        SESSION.reset()
    try:
        completed = subprocess.run(
            [client_path(), "-c", command], cwd="/", env=client_environment(timeout, cwd),
            stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
            timeout=timeout + 30,
        )
    except subprocess.TimeoutExpired:
        return tool_result(f"agents-shell did not answer within {timeout + 30} s", is_error=True)
    except OSError as error:
        return tool_result(f"agents-shell could not be started: {error}", is_error=True)
    outcome = {"exit_code": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr}
    if completed.returncode == EXIT_DENIED:
        outcome["denied"] = True
    if completed.returncode == EXIT_TIMEOUT:
        outcome["timed_out"] = True
    if completed.returncode == EXIT_BUSY and not completed.stdout and completed.stderr.startswith(BUSY_MARK):
        outcome["session_busy"] = True
    text = f"exit_code: {completed.returncode}\n--- stdout ---\n{completed.stdout}--- stderr ---\n{completed.stderr}"
    return tool_result(text, is_error=completed.returncode != 0, structured=outcome)


def tool_result(text: str, *, is_error: bool, structured: dict[str, Any] | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}], "isError": is_error}
    if structured is not None:
        result["structuredContent"] = structured
    return result


class ProtocolError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def handle(method: str, params: Any) -> Any:
    if method == "initialize":
        requested = params.get("protocolVersion") if isinstance(params, dict) else None
        return {
            "protocolVersion": requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        if not isinstance(params, dict) or params.get("name") != TOOL_NAME:
            raise ProtocolError(INVALID_PARAMS, f"unknown tool; the only tool is {TOOL_NAME}")
        return shell_exec(params.get("arguments", {}))
    raise ProtocolError(METHOD_NOT_FOUND, f"method not found: {method}")


def respond(message: Any) -> dict[str, Any] | None:
    """The response to one JSON-RPC message, or None for a notification."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return error_response(message.get("id") if isinstance(message, dict) else None, INVALID_REQUEST, "invalid request")
    if "id" not in message:
        return None  # notifications (initialized, cancelled) need no answer
    try:
        return {"jsonrpc": "2.0", "id": message["id"], "result": handle(message["method"], message.get("params"))}
    except ProtocolError as error:
        return error_response(message["id"], error.code, str(error))


def error_response(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def serve(stdin=None, stdout=None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            response = error_response(None, PARSE_ERROR, "parse error")
        else:
            response = respond(message)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(serve())
