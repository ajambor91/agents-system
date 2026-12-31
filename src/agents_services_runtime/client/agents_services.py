#!/usr/bin/python3 -I
"""agents-services: the services of the house for agent accounts, a client of agents_services_runtime.

Standalone on purpose (standard library only): it is installed root:root 0755
outside the application directory, which agent accounts cannot read. The
installer renders SOCKET_PATH; AGENTS_SERVICES_SOCKET overrides it (tests, dev).
The runtime knows the caller from SO_PEERCRED and signs with that account's key,
so pointing the client at another socket gains nothing.

Usage:
    agents-services                        list of commands
    agents-services COMMAND                help of one command
    agents-services COMMAND --flag VALUE   run it; --flag=VALUE works too, a value
                                           "-" is read from stdin (once)
    --json                                 print the whole answer as JSON

Exit status: 0 done, 1 refused or failed, 2 bad usage.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import uuid

SOCKET_PATH = "{{SYSTEM_SERVICES_RUNTIME_SOCKET}}"
MODULE_NAME = "agents_services_runtime"
TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 8 * 1024 * 1024


class UsageError(Exception):
    pass


def parse(arguments: list[str]) -> tuple[str | None, dict[str, object], bool]:
    """(command, flags, as_json); a flag without a value is True. The runtime checks the names."""
    command, flags, as_json = None, {}, False
    index = 0
    while index < len(arguments):
        word = arguments[index]
        index += 1
        if not word.startswith("--"):
            if command is not None or flags:
                raise UsageError(f"nieoczekiwane słowo: {word}; wartość ze spacjami ujmij w cudzysłów")
            command = word
            continue
        name, separator, value = word[2:].partition("=")
        if name == "json" and not separator:
            as_json = True
            continue
        if name in ("help", ""):
            return command, {}, as_json
        if name in flags:
            raise UsageError(f"--{name} podano dwa razy")
        if separator:
            flags[name] = value
        elif index < len(arguments) and not arguments[index].startswith("--"):
            flags[name] = arguments[index]
            index += 1
        else:
            flags[name] = True
    return command, flags, as_json


def with_stdin(flags: dict[str, object]) -> dict[str, object]:
    names = [name for name, value in flags.items() if value == "-"]
    if len(names) > 1:
        raise UsageError("ze standardowego wejścia można wziąć tylko jedną wartość")
    return {**flags, names[0]: sys.stdin.read()} if names else flags


def call(method: str, command: str | None, flags: dict[str, object]) -> dict:
    request = {
        "request_id": str(uuid.uuid4()),
        "operation": method,
        "payload": {
            "module_name": None,
            "method": method,
            "kwargs": {"module_name": MODULE_NAME, "method_name": command, "flags": flags},
        },
        "metadata": {},
    }
    path = os.environ.get("AGENTS_SERVICES_SOCKET") or SOCKET_PATH
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(TIMEOUT_SECONDS)
        connection.connect(path)
        connection.sendall((json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8"))
        received = bytearray()
        while not received.endswith(b"\n"):
            chunk = connection.recv(65536)
            if not chunk or len(received) > MAX_RESPONSE_BYTES:
                raise ValueError("odpowiedź urwana albo za duża")
            received += chunk
    response = json.loads(received)
    if response.get("request_id") != request["request_id"]:
        raise ValueError("odpowiedź na inne żądanie")
    if response.get("successful"):
        return response["result"]
    return {"status": False, "message": str((response.get("error") or {}).get("message", "nieznany błąd"))}


def main(arguments: list[str]) -> int:
    try:
        command, flags, as_json = parse(arguments)
        answer = call("execute", command, with_stdin(flags)) if command and flags else call("help", command, {})
    except UsageError as exc:
        print(f"agents-services: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"agents-services: usługi nie odpowiadają: {exc}", file=sys.stderr)
        return 1
    is_done = bool(answer.get("status"))
    if as_json:
        print(json.dumps(answer, ensure_ascii=False, indent=2))
    else:
        print(answer.get("message", ""), file=sys.stdout if is_done else sys.stderr)
    return 0 if is_done else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
