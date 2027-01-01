"""Waiting for a runtime that a test has just started in a thread."""
from __future__ import annotations

from pathlib import Path
import socket
import time


def wait_until_listening(path: Path, seconds: float = 5) -> None:
    """The file of a socket appears a moment before anybody listens on it, so only an accepted connection counts."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            with socket.socket(socket.AF_UNIX) as probe:
                probe.connect(str(path))
                return
        except (FileNotFoundError, ConnectionRefusedError):
            if time.monotonic() > deadline:
                raise AssertionError(f"nobody listens on {path}") from None
            time.sleep(0.01)
