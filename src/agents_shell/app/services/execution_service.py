from __future__ import annotations

import logging
import os
import signal
import subprocess
import threading
import time
from typing import IO, Any

from ..models import Caller, ExecutionResult, ShellRequest


LOGGER = logging.getLogger(__name__)


class ExecutionService:
    """Run one command with /bin/bash as the caller.

    - As root (the runtime) the child switches to the caller's uid, gid and
      supplementary groups before exec; without root the caller must be this
      process's own user.
    - The working directory is entered by `env --chdir` after the switch, so a
      caller cannot start in a directory it could not enter itself.
    - The command runs with no_new_privs (`setpriv --no-new-privs`), so sudo and
      setuid binaries cannot raise it above the caller. It is set per command,
      not on the unit: with NoNewPrivileges= systemd starts the runtime without
      CAP_SETUID and it could not switch users at all.
    - bash runs with --noprofile --norc and a minimal environment, in its own
      session; on timeout the whole process group gets SIGTERM, then SIGKILL.
    - stdout and stderr are read up to a byte limit each; the rest is discarded.
    """

    BASH = "/bin/bash"
    ENV = "/usr/bin/env"
    SETPRIV = "/usr/bin/setpriv"
    PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    UMASK = 0o077
    OUTPUT_LIMIT_BYTES = 256 * 1024
    KILL_GRACE_SECONDS = 2.0

    def run(self, request: ShellRequest) -> ExecutionResult:
        caller = request.caller
        argv = [self.SETPRIV, "--no-new-privs", self.ENV, f"--chdir={request.cwd}",
                self.BASH, "--noprofile", "--norc", "-c", request.command]
        started = time.monotonic()
        process = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd="/",
            env=self._environment(caller),
            start_new_session=True,
            umask=self.UMASK,
            close_fds=True,
            **self._identity(caller),
        )
        readers = {name: _LimitedReader(stream, self.OUTPUT_LIMIT_BYTES) for name, stream in
                   (("stdout", process.stdout), ("stderr", process.stderr))}
        timed_out = False
        try:
            process.wait(timeout=request.timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            LOGGER.warning("Shell command timed out: user=%s pid=%s timeout=%s", caller.user, process.pid, request.timeout_seconds)
            self._terminate(process)
        for reader in readers.values():
            reader.join()
        return ExecutionResult(
            returncode=process.returncode,
            stdout=readers["stdout"].text,
            stderr=readers["stderr"].text,
            stdout_truncated=readers["stdout"].truncated,
            stderr_truncated=readers["stderr"].truncated,
            timed_out=timed_out,
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    def _identity(self, caller: Caller) -> dict[str, Any]:
        if os.geteuid() == 0:
            if caller.uid == 0:
                return {}
            return {"user": caller.uid, "group": caller.gid, "extra_groups": list(caller.groups)}
        if caller.uid != os.geteuid():
            raise PermissionError(f"Cannot run a command as {caller.user} without root")
        return {}

    def _environment(self, caller: Caller) -> dict[str, str]:
        return {
            "HOME": caller.home,
            "USER": caller.user,
            "LOGNAME": caller.user,
            "SHELL": self.BASH,
            "PATH": self.PATH,
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "TERM": "dumb",
            "AGENTS_SHELL": "1",
        }

    def _terminate(self, process: subprocess.Popen[bytes]) -> None:
        for sig, wait in ((signal.SIGTERM, self.KILL_GRACE_SECONDS), (signal.SIGKILL, None)):
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                return
            try:
                process.wait(timeout=wait)
                return
            except subprocess.TimeoutExpired:
                continue


class _LimitedReader:
    """Drain a pipe in a thread, keeping at most limit bytes."""

    CHUNK = 64 * 1024

    def __init__(self, stream: IO[bytes] | None, limit: int) -> None:
        self._stream = stream
        self._limit = limit
        self._data = bytearray()
        self.truncated = False
        self._thread = threading.Thread(target=self._drain, daemon=True, name="agents-shell-output")
        self._thread.start()

    def _drain(self) -> None:
        if self._stream is None:
            return
        with self._stream:
            while chunk := self._stream.read1(self.CHUNK):
                room = self._limit - len(self._data)
                if room > 0:
                    self._data.extend(chunk[:room])
                if len(chunk) > room:
                    self.truncated = True

    def join(self) -> None:
        self._thread.join()

    @property
    def text(self) -> str:
        return self._data.decode("utf-8", errors="replace")
