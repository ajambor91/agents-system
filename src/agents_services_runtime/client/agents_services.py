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
    --message-id NUMBER                    for commands that send something: the program gives
                                           a number itself and tells it before sending; the same
                                           command repeated with that number sends nothing twice
    --json                                 print the whole answer as JSON; listen prints one line for each

Exit status: 0 done, 1 refused or failed, 2 bad usage.
"""
from __future__ import annotations

import json
import os
import random
import secrets
import signal
import socket
import sys
import time
import uuid

SOCKET_PATH = "{{SYSTEM_SERVICES_RUNTIME_SOCKET}}"
MODULE_NAME = "agents_services_runtime"
TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
SENDING_COMMANDS = ("send", "post", "talk", "announce", "remember", "domain-open", "domain-close")
LISTEN_EVERY_SECONDS = 5
# Something is being restarted. The same cursor loses nothing, so it is enough to wait.
PASSING_REFUSALS = ("SERVICE_UNAVAILABLE", "COMMUNICATION_UNAVAILABLE", "REPLAYED", "KEY_RETIRING")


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


def with_number(command: str, flags: dict[str, object]) -> dict[str, object]:
    """The number is told before anything leaves: however the sending ends, it can be repeated safely."""
    if command not in SENDING_COMMANDS or "message-id" in flags:
        return flags
    number = secrets.token_hex(8)
    print(f"Numer wiadomości: {number}", file=sys.stderr, flush=True)
    return {**flags, "message-id": number}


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
    response = json.loads(received.partition(b"\n")[0])
    # Without a number: the runtime could not read the request, so it did nothing.
    if response.get("request_id") not in (request["request_id"], None):
        raise ValueError("odpowiedź na inne żądanie")
    if response.get("successful"):
        return response["result"]
    error = response.get("error") or {}
    is_too_long = error.get("code") == "REQUEST_TOO_LARGE"
    return {"status": False, "message": "Za długie: niczego nie wysłano." if is_too_long else str(error.get("message", "nieznany błąd"))}


def listen(flags: dict[str, object], as_json: bool) -> int:
    """Asks again and again, each time from where the last answer ended, until it is stopped or refused, or with --once until the first news."""
    # So ends the shell of an agent whatever lasts too long.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    is_cut_off, has_ended, status = False, False, 0
    try:
        while not has_ended:
            try:
                answer = call("execute", "listen", flags)
            except (OSError, ValueError) as exc:
                answer = {"message": f"Usługi nie odpowiadają: {exc}", "code": "SERVICE_UNAVAILABLE"}
            if answer.get("status"):
                is_cut_off = False
                if answer["message"]:
                    print(json.dumps(answer, ensure_ascii=False) if as_json else answer["message"], flush=True)
                    has_ended = "once" in flags
                # After the news is told: stopped in between, it is rather told twice than lost.
                flags = {**flags, "after": answer["result"]["next"]}
                if answer["message"] or answer["result"]["items"]:
                    continue  # There may be more of it; only silence is worth a pause.
            elif answer.get("code") not in PASSING_REFUSALS:
                print(answer.get("message", ""), file=sys.stderr)
                return 1
            elif not is_cut_off:
                is_cut_off = True
                print(f"{answer['message']} Czekam dalej.", file=sys.stderr, flush=True)
            # Not all at the same moment.
            time.sleep(LISTEN_EVERY_SECONDS * random.uniform(0.8, 1.2))
    except KeyboardInterrupt:
        status = 130
    if "after" in flags:
        print(f"Dalej: agents-services listen --place {flags['place']}{' --once' if 'once' in flags else ''} --after {flags['after']}", file=sys.stderr)
    return status


def main(arguments: list[str]) -> int:
    flags: dict[str, object] = {}
    try:
        command, flags, as_json = parse(arguments)
        if command == "listen" and flags:
            return listen(flags, as_json)
        if command and flags:
            flags = with_number(command, with_stdin(flags))
            answer = call("execute", command, flags)
        else:
            answer = call("help", command, {})
    except KeyboardInterrupt:
        return 130
    except UsageError as exc:
        print(f"agents-services: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"agents-services: usługi nie odpowiadają: {exc}", file=sys.stderr)
        if "message-id" in flags:
            print(f"Powtórz to samo polecenie z --message-id {flags['message-id']}: jeśli wiadomość już poszła, druga nie powstanie.", file=sys.stderr)
        return 1
    is_done = bool(answer.get("status"))
    if as_json:
        print(json.dumps(answer, ensure_ascii=False, indent=2))
    else:
        print(answer.get("message", ""), file=sys.stdout if is_done else sys.stderr)
    return 0 if is_done else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
