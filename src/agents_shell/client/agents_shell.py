#!/usr/bin/python3 -I
"""agents-shell: login shell of agent accounts, a client of the agents_shell runtime.

Standalone on purpose (standard library only): it is installed root:root 0755
outside the application directory, which agent accounts cannot read. The
installer renders SOCKET_PATH; AGENTS_SHELL_SOCKET overrides it (tests, dev).
The runtime identifies the caller by SO_PEERCRED and runs the command as that
account, so pointing the client at another socket gains nothing.

Usage, like sh:
    agents-shell -c COMMAND [NAME [ARG...]]   one command; ARGs become $1...
    agents-shell [-l|-i|-s|--login]           read commands from stdin, one per line
    agents-shell SCRIPT [ARG...]              run a script with /bin/bash

-l, -i, --login, --noprofile and --norc are accepted and ignored; -e, -u, -x
and -v are passed to the command as `set -e` etc. A login shell started with
argv[0] beginning with "-" behaves like -l.

Every command runs in a fresh bash in the runtime, stdin is not forwarded and
the environment is minimal. The interactive loop is one session: the runtime
keeps the directory and exported variables from one command to the next.
`-c` and scripts keep nothing unless AGENTS_SHELL_SESSION names a session.

Environment:
    AGENTS_SHELL_TIMEOUT  seconds, 1..3600, default 300
    AGENTS_SHELL_SESSION  session id for -c and scripts; they then start in the
                          session's directory instead of the current one
    AGENTS_SHELL_CWD      with a session: move it to this directory first
Exit status: the command's status; 124 on timeout, 126 when the policy denies
the command, 75 when the session is busy with another command (this one did not
run), 2 on bad usage, 1 when the runtime is unreachable or fails.
"""
from __future__ import annotations

import json
import os
import shlex
import socket
import sys
import uuid

SOCKET_PATH = "{{SYSTEM_SHELL_RUNTIME_SOCKET}}"
MODULE_NAME = "agents_shell"
METHOD_NAME = "shell_exec"
DEFAULT_TIMEOUT = 300
MAX_TIMEOUT = 3600
MAX_RESPONSE_BYTES = 8 * 1024 * 1024

EXIT_FAILURE = 1
EXIT_USAGE = 2
EXIT_BUSY = 75  # EX_TEMPFAIL of sysexits.h: try again later
EXIT_DENIED = 126
EXIT_TIMEOUT = 124

IGNORED_LONG_OPTIONS = {"--login", "--noprofile", "--norc"}
IGNORED_SHORT_OPTIONS = set("lis")
SET_SHORT_OPTIONS = set("euxv")


class ShellError(Exception):
    """A failure reported to the user, with the exit status to use."""

    def __init__(self, message: str, status: int = EXIT_FAILURE) -> None:
        super().__init__(message)
        self.status = status


class Invocation:
    """Parsed argv: a command string, a script, or the interactive loop."""

    def __init__(self) -> None:
        self.command: str | None = None
        self.script: str | None = None
        self.arguments: list[str] = []
        self.set_options: list[str] = []

    @classmethod
    def parse(cls, argv: list[str]) -> Invocation:
        invocation = cls()
        read_command = False
        index = 0
        while index < len(argv):
            argument = argv[index]
            if argument == "--":
                index += 1
                break
            if argument in IGNORED_LONG_OPTIONS:
                index += 1
                continue
            if argument.startswith("--") or argument == "-" or not argument.startswith("-"):
                if argument.startswith("--"):
                    raise ShellError(f"agents-shell: {argument}: unsupported option", EXIT_USAGE)
                break
            for letter in argument[1:]:
                if letter == "c":
                    read_command = True
                elif letter in SET_SHORT_OPTIONS:
                    invocation.set_options.append(letter)
                elif letter not in IGNORED_SHORT_OPTIONS:
                    raise ShellError(f"agents-shell: -{letter}: unsupported option", EXIT_USAGE)
            index += 1
        rest = argv[index:]
        if read_command:
            if not rest:
                raise ShellError("agents-shell: -c: option requires an argument", EXIT_USAGE)
            invocation.command = rest[0]
            # bash -c COMMAND NAME ARG...: NAME is $0, which cannot be set here.
            invocation.arguments = rest[2:]
        elif rest:
            invocation.script, invocation.arguments = rest[0], rest[1:]
        return invocation

    def command_string(self) -> str | None:
        """The text sent to the runtime, or None for the interactive loop."""
        if self.script is not None:
            return shlex.join(["/bin/bash", "--", self.script, *self.arguments])
        if self.command is None:
            return None
        prefix = ""
        if self.set_options:
            prefix += "set -" + "".join(self.set_options) + "\n"
        if self.arguments:
            prefix += "set -- " + shlex.join(self.arguments) + "\n"
        return prefix + self.command


class RuntimeClient:
    """One newline-delimited JSON request per command, as lib.unix_socket sends it."""

    def __init__(self, socket_path: str, timeout_seconds: int) -> None:
        self._socket_path = socket_path
        self._timeout_seconds = timeout_seconds

    @classmethod
    def from_environment(cls) -> RuntimeClient:
        socket_path = os.environ.get("AGENTS_SHELL_SOCKET") or SOCKET_PATH
        if "{{" in socket_path:
            raise ShellError("agents-shell: socket path is not configured (install agents-system)")
        raw_timeout = os.environ.get("AGENTS_SHELL_TIMEOUT", "")
        timeout = DEFAULT_TIMEOUT
        if raw_timeout:
            try:
                timeout = int(raw_timeout)
            except ValueError:
                raise ShellError(f"agents-shell: AGENTS_SHELL_TIMEOUT must be an integer: {raw_timeout!r}", EXIT_USAGE)
            if not 1 <= timeout <= MAX_TIMEOUT:
                raise ShellError(f"agents-shell: AGENTS_SHELL_TIMEOUT must be 1..{MAX_TIMEOUT}", EXIT_USAGE)
        return cls(socket_path, timeout)

    def run(self, command: str, cwd: str | None, session: str | None = None) -> dict:
        flags: dict = {"command": command, "timeout": self._timeout_seconds}
        if cwd:
            flags["cwd"] = cwd
        if session:
            flags["session"] = session
        request = {
            "request_id": str(uuid.uuid4()),
            "operation": "execute",
            "payload": {
                "module_name": None,
                "method": "execute",
                "kwargs": {
                    "module_name": MODULE_NAME,
                    "method_name": METHOD_NAME,
                    "flags": flags,
                },
            },
            "metadata": {},
        }
        frame = (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(self._timeout_seconds + 30)
                connection.connect(self._socket_path)
                connection.sendall(frame)
                response = self._read_frame(connection)
        except (FileNotFoundError, ConnectionRefusedError):
            raise ShellError(f"agents-shell: shell runtime is not running ({self._socket_path})")
        except PermissionError:
            raise ShellError(f"agents-shell: no access to the shell runtime socket ({self._socket_path})")
        except (OSError, ValueError) as exc:
            raise ShellError(f"agents-shell: shell runtime connection failed: {exc}")
        if response.get("request_id") != request["request_id"]:
            raise ShellError("agents-shell: shell runtime answered another request")
        if not response.get("successful"):
            error = response.get("error") or {}
            raise ShellError(f"agents-shell: shell runtime error: {error.get('message') or error}")
        result = response.get("result")
        if not isinstance(result, dict):
            raise ShellError("agents-shell: shell runtime returned no result")
        return result

    @staticmethod
    def _read_frame(connection: socket.socket) -> dict:
        buffer = bytearray()
        while not buffer.endswith(b"\n"):
            chunk = connection.recv(65536)
            if not chunk:
                raise ValueError("connection closed before the response")
            buffer.extend(chunk)
            if len(buffer) > MAX_RESPONSE_BYTES:
                raise ValueError("response too large")
        document = json.loads(buffer.decode("utf-8"))
        if not isinstance(document, dict):
            raise ValueError("response is not an object")
        return document


def report(result: dict) -> int:
    """Write the command's output and return its exit status."""
    sys.stdout.write(result.get("stdout") or "")
    sys.stdout.flush()
    sys.stderr.write(result.get("stderr") or "")
    status = result.get("status")
    if status == "completed":
        code = result.get("returncode")
        if not isinstance(code, int):
            return EXIT_FAILURE
        return 128 - code if code < 0 else code
    if status == "timeout":
        sys.stderr.write("agents-shell: command timed out\n")
        return EXIT_TIMEOUT
    if status == "denied":
        decision = result.get("decision") or {}
        reason = decision.get("reason") or "not allowed"
        sys.stderr.write(f"agents-shell: denied by policy {decision.get('rule')}: {reason}\n")
        return EXIT_DENIED
    if status == "session_busy":
        # agents-shell-mcp recognises this line; a command that itself exits 75 does not write it.
        sys.stderr.write("agents-shell: session_busy: the session is running another command; this one was not started\n")
        return EXIT_BUSY
    sys.stderr.write(f"agents-shell: {result.get('error') or 'failed'}: {result.get('details') or status}\n")
    return EXIT_FAILURE


def current_directory() -> str:
    try:
        return os.getcwd()
    except OSError:
        return os.path.expanduser("~")


def interactive(client: RuntimeClient) -> int:
    """One session: the first command starts here, the next where the last one ended."""
    session = uuid.uuid4().hex
    directory = current_directory()
    start: str | None = directory
    status = 0
    prompt = sys.stdin.isatty()
    while True:
        if prompt:
            sys.stderr.write(f"agents-shell:{directory}$ ")
            sys.stderr.flush()
        line = sys.stdin.readline()
        if not line:
            return status
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            words = shlex.split(line)
        except ValueError:
            words = []
        if words and words[0] == "exit" and len(words) <= 2:
            try:
                return int(words[1]) if len(words) == 2 else status
            except ValueError:
                return EXIT_USAGE
        try:
            result = client.run(line, start, session)
            state = result.get("session")
            if isinstance(state, dict) and isinstance(state.get("cwd"), str):
                directory, start = state["cwd"], None
            status = report(result)
        except ShellError as exc:
            sys.stderr.write(f"{exc}\n")
            status = exc.status


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    try:
        invocation = Invocation.parse(arguments)
        client = RuntimeClient.from_environment()
        command = invocation.command_string()
        if command is None:
            return interactive(client)
        session = os.environ.get("AGENTS_SHELL_SESSION") or None
        cwd = os.environ.get("AGENTS_SHELL_CWD") if session else current_directory()
        return report(client.run(command, cwd, session))
    except ShellError as exc:
        sys.stderr.write(f"{exc}\n")
        return exc.status
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
