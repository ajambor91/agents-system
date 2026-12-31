"""A device-code login of OpenClaw, kept alive until the user confirms the code."""
from __future__ import annotations

import fcntl
import logging
import os
import pty
import re
import select
import signal
import struct
import subprocess
import termios
import threading
import time

from ..ports import PendingLogin

LOGGER = logging.getLogger(__name__)


class DeviceLogin(PendingLogin):
    """Run `openclaw models auth login --device-code` on a pseudo-terminal.

    OpenClaw refuses to log in without a terminal, and its gateway drops a
    login when the connection that started it closes. The command therefore
    keeps running here, in the resident runtime: it prints the address and the
    code, then waits until the user enters the code or the code expires.
    Its output holds the one-time code, so it is never logged.
    """

    LIFETIME_SECONDS = 16 * 60  # the code itself is valid for 15 minutes
    EXIT_GRACE_SECONDS = 20
    STOP_GRACE_SECONDS = 5
    POLL_SECONDS = 0.5
    # The login redraws a spinner several times a second; only the end matters.
    KEPT_CHARACTERS = 16 * 1024
    REPORTED_LINES = 6
    # Wide enough that OpenClaw does not break the address or the code across lines.
    ROWS, COLUMNS = 50, 200

    _ESCAPES = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_78]")
    _URL = re.compile(r"\bURL:\s+<?(https://[^\s<>]+)>?\s")
    _CODE = re.compile(r"\bCode:\s+([A-Z0-9][A-Z0-9-]{3,31})\s")
    _VALIDITY = re.compile(r"expires in (\d{1,3}) minutes?")
    _FRAME = "│|◇◆●○■▲╭╮╰╯├┤─ \t"

    def __init__(self, command: list[str], profile_id: str, started_marker: str,
                 known_failures: dict[str, str] | None = None) -> None:
        """known_failures: text in the output -> what to tell the user instead of it."""
        self._profile_id = profile_id
        self._marker = started_marker
        self._known_failures = known_failures or {}
        self._saved_text = f"Auth profile: {profile_id} "
        self._changed = threading.Condition()
        self._text = ""
        self._state = self.WAITING
        self._url: str | None = None
        self._code: str | None = None
        self._expires_at: float | None = None
        self._reason: str | None = None
        self._saved = False
        self._cancelled = False
        self._deadline = time.monotonic() + self.LIFETIME_SECONDS
        self._terminal, slave = pty.openpty()
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", self.ROWS, self.COLUMNS, 0, 0))
            # Its own session: the whole process tree can be stopped at once.
            self._process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        except BaseException:
            os.close(self._terminal)
            raise
        finally:
            os.close(slave)
        self._reader = threading.Thread(target=self._read, name="device-login", daemon=True)
        self._reader.start()

    # ============================
    # PendingLogin
    # ============================

    @property
    def state(self) -> str:
        with self._changed:
            return self._state

    @property
    def verification_url(self) -> str | None:
        return self._url

    @property
    def user_code(self) -> str | None:
        return self._code

    @property
    def expires_at(self) -> float | None:
        return self._expires_at

    @property
    def reason(self) -> str | None:
        return self._reason

    def wait_for_code(self, timeout: float) -> bool:
        with self._changed:
            self._changed.wait_for(lambda: self._code is not None or self._state != self.WAITING, timeout)
            return self._code is not None and self._state == self.WAITING

    def cancel(self) -> None:
        with self._changed:
            if self._state != self.WAITING:
                return
            self._cancelled = True
        self._stop()
        self._reader.join(self.STOP_GRACE_SECONDS)

    # ============================
    # THE COMMAND
    # ============================

    def _read(self) -> None:
        expired = False
        try:
            while True:
                if time.monotonic() >= self._deadline:
                    expired = True
                    break
                if not select.select([self._terminal], [], [], self.POLL_SECONDS)[0]:
                    if self._process.poll() is not None:
                        break  # a leftover child may still hold the terminal open
                    continue
                try:
                    data = os.read(self._terminal, 65536)
                except OSError:  # EIO: the command closed its terminal
                    data = b""
                if not data:
                    break
                self._take(data.decode("utf-8", errors="replace"))
        except Exception as exc:
            LOGGER.exception("Reading the login of %s failed", self._profile_id)
            self._reason = str(exc)
        finally:
            self._finish(expired)

    def _take(self, chunk: str) -> None:
        with self._changed:
            text = self._text + chunk.replace("\r\n", "\n").replace("\r", "\n")
            # An escape sequence may be cut by the end of a chunk; it is removed with the next one.
            self._text = self._ESCAPES.sub("", text)[-self.KEPT_CHARACTERS:]
            if self._code is None:
                url, code = self._URL.search(self._text), self._CODE.search(self._text)
                if url and code:
                    validity = self._VALIDITY.search(self._text)
                    self._url, self._code = url.group(1), code.group(1)
                    self._expires_at = time.time() + 60 * int(validity.group(1) if validity else 15)
            if not self._saved and self._saved_text in self._text:
                # Saved; OpenClaw may still ask about model access, and nobody is there to answer.
                self._saved = True
                self._deadline = min(self._deadline, time.monotonic() + self.EXIT_GRACE_SECONDS)
            self._changed.notify_all()

    def _finish(self, expired: bool) -> None:
        try:
            if not expired:
                self._process.wait(self.STOP_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            pass
        self._stop()
        os.close(self._terminal)
        with self._changed:
            if self._saved or (self._process.returncode == 0 and not self._cancelled):
                self._state = self.COMPLETED
            elif self._cancelled:
                self._state = self.CANCELLED
            else:
                self._state = self.FAILED
                self._reason = self._reason or ("kod wygasł, zanim go potwierdzono" if expired else self._last_lines())
            self._text = ""
            self._changed.notify_all()
        LOGGER.info("Login finished: profile=%s state=%s", self._profile_id, self._state)

    def _stop(self) -> None:
        """Stop the command with everything it started; safe to call again."""
        for signal_number in (signal.SIGTERM, signal.SIGKILL):
            if self._process.poll() is not None:
                return
            try:
                os.killpg(self._process.pid, signal_number)
            except ProcessLookupError:
                pass
            try:
                self._process.wait(self.STOP_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                continue

    def _last_lines(self) -> str:
        text = self._text.rpartition(self._marker)[2]
        for sign, reason in self._known_failures.items():
            if sign in text:
                return reason
        lines = [line.strip(self._FRAME) for line in text.splitlines()]
        lines = [line for line in lines if line]
        return "\n".join(lines[-self.REPORTED_LINES:]) or f"openclaw zakończył się kodem {self._process.returncode}"
