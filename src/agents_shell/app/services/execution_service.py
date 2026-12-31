from __future__ import annotations

from dataclasses import replace
import fcntl
import logging
import os
import re
import select
import shlex
import signal
import subprocess
import threading
import time
from typing import IO, Any

from ..models import Caller, ExecutionResult, SessionState, ShellRequest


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
      The answer does not wait for background jobs that keep them open.
    - A session command starts from the state of the previous one and leaves its
      own: the directory and exported variables, written by an EXIT trap. The
      state goes through memfds and is applied by the caller's bash, after
      no_new_privs is set, so nothing in it (LD_PRELOAD) reaches setpriv.
    """

    BASH = "/bin/bash"
    ENV = "/usr/bin/env"
    SETPRIV = "/usr/bin/setpriv"
    PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    UMASK = 0o077
    OUTPUT_LIMIT_BYTES = 256 * 1024
    KILL_GRACE_SECONDS = 2.0
    STATE_LIMIT_BYTES = 256 * 1024
    STATE_END = "END"
    # $1: fd with the state to restore, $2: fd for the state to save, $3: the command.
    # One line, so bash reports the command's own line numbers.
    SESSION_SCRIPT = (
        r'''trap '{ builtin printf "%s\0" "$(builtin pwd)"; /usr/bin/env -0; '''
        r'''builtin printf "END\0"; } 2>/dev/null >&'"$2" EXIT; '''
        r'''builtin eval "$(/usr/bin/cat <&"$1")"; builtin eval "set --; $3"'''
    )
    VARIABLE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
    # Identity and per-process values are set for every command; BASH_ENV and ENV
    # would run a file CommandPolicy never sees; the rest are read-only in bash.
    NOT_KEPT = frozenset({
        "HOME", "USER", "LOGNAME", "SHELL", "AGENTS_SHELL", "PWD", "OLDPWD", "SHLVL", "_",
        "BASH_ENV", "ENV", "SHELLOPTS", "BASHOPTS", "BASHPID", "UID", "EUID", "PPID",
    })

    def run(self, request: ShellRequest) -> ExecutionResult:
        if request.session is None:
            return self._run(request, request.cwd, [request.command])
        restore = os.memfd_create("agents-shell-restore")
        saved = os.memfd_create("agents-shell-saved", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        try:
            os.write(restore, self._restore_script(request).encode("utf-8"))
            os.lseek(restore, 0, os.SEEK_SET)
            # Fixed size: a command cannot fill the runtime's memory through this file.
            os.ftruncate(saved, self.STATE_LIMIT_BYTES)
            fcntl.fcntl(saved, fcntl.F_ADD_SEALS, fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK)
            # A directory from the session may be gone; the restore script handles that.
            cwd = "/" if request.cwd_from_session else request.cwd
            arguments = [self.SESSION_SCRIPT, "bash", str(restore), str(saved), request.command]
            result = self._run(request, cwd, arguments, pass_fds=(restore, saved))
            return replace(result, state=self._read_state(saved))
        finally:
            os.close(restore)
            os.close(saved)

    def _run(self, request: ShellRequest, cwd: str, bash_arguments: list[str],
             pass_fds: tuple[int, ...] = ()) -> ExecutionResult:
        caller = request.caller
        argv = [self.SETPRIV, "--no-new-privs", self.ENV, f"--chdir={cwd}",
                self.BASH, "--noprofile", "--norc", "-c", *bash_arguments]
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
            pass_fds=pass_fds,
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
            reader.finish()
        return ExecutionResult(
            returncode=process.returncode,
            stdout=readers["stdout"].text,
            stderr=readers["stderr"].text,
            stdout_truncated=readers["stdout"].truncated,
            stderr_truncated=readers["stderr"].truncated,
            timed_out=timed_out,
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    def _restore_script(self, request: ShellRequest) -> str:
        """Shell text that puts the session's directory and variables in place."""
        lines = []
        if request.cwd_from_session:
            cwd = shlex.quote(request.cwd)
            lines += [
                f"builtin cd -- {cwd} 2>/dev/null || {{ builtin cd; "
                f"builtin echo agents-shell: session directory is gone, back in \"$PWD\": {cwd} >&2; }}",
                "unset OLDPWD",
            ]
        if request.state is not None:
            lines += [f"export {name}={shlex.quote(value)}" for name, value in request.state.environment.items()]
        return "\n".join(lines)

    def _read_state(self, descriptor: int) -> SessionState | None:
        """The state the command left, or None when it did not finish writing one."""
        entries = os.pread(descriptor, self.STATE_LIMIT_BYTES, 0).split(b"\0")
        try:
            cwd = entries[0].decode("utf-8")
            end = entries.index(self.STATE_END.encode("ascii"), 1)
        except ValueError:
            # Killed with SIGKILL, replaced by `exec`, its own EXIT trap, or over the limit.
            return None
        if not cwd.startswith("/"):
            return None
        environment = {}
        for entry in entries[1:end]:
            try:
                name, _, value = entry.decode("utf-8").partition("=")
            except UnicodeDecodeError:
                continue
            if name not in self.NOT_KEPT and self.VARIABLE_NAME.fullmatch(name):
                environment[name] = value
        return SessionState(cwd=cwd, environment=environment)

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
    """Drain a pipe in a thread, keeping at most limit bytes.

    finish() returns once everything written so far is read. It does not wait
    for the end of the pipe: a background job may hold it open for hours.
    """

    CHUNK = 64 * 1024
    POLL_MS = 100
    FINISH_SECONDS = 2.0

    def __init__(self, stream: IO[bytes] | None, limit: int) -> None:
        self._stream = stream
        self._limit = limit
        self._data = bytearray()
        self.truncated = False
        self._finish_by: float | None = None
        self._thread = threading.Thread(target=self._drain, daemon=True, name="agents-shell-output")
        self._thread.start()

    def _drain(self) -> None:
        if self._stream is None:
            return
        with self._stream:
            descriptor = self._stream.fileno()
            poller = select.poll()
            poller.register(descriptor, select.POLLIN | select.POLLHUP)
            while True:
                finish_by = self._finish_by
                if finish_by is not None and time.monotonic() > finish_by:
                    return
                if not poller.poll(self.POLL_MS):
                    if finish_by is not None:
                        return
                    continue
                chunk = os.read(descriptor, self.CHUNK)
                if not chunk:
                    return
                room = self._limit - len(self._data)
                if room > 0:
                    self._data.extend(chunk[:room])
                if len(chunk) > room:
                    self.truncated = True

    def finish(self) -> None:
        self._finish_by = time.monotonic() + self.FINISH_SECONDS
        self._thread.join()

    @property
    def text(self) -> str:
        return self._data.decode("utf-8", errors="replace")
