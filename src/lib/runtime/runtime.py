"""Lifecycle of one runtime process: socket, permissions, signals, shutdown."""

from __future__ import annotations

import grp
import logging
import os
import signal
import socket
import stat
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .abstract import AbstractRuntimeDispatcher, AbstractRuntimeGate
from .application_dispatcher import ApplicationDispatcher
from .models import Request, RuntimeSettings
from .runtime_server import RuntimeServer

LOGGER = logging.getLogger(__name__)


class Runtime:
    """Serve one dispatcher on a Unix socket until SIGTERM, SIGINT or stop().

    on_started runs once the socket is bound and has its group and mode, before
    requests are served: a runtime can announce itself to another process
    there. If it raises, the runtime stops and removes its socket.

    gate judges every request before the dispatcher sees it. Without one the
    socket's permissions are the only protection.
    """

    def __init__(
        self,
        settings: RuntimeSettings,
        dispatcher: AbstractRuntimeDispatcher,
        *,
        on_started: Callable[[], None] | None = None,
        gate: AbstractRuntimeGate | None = None,
    ) -> None:
        self._settings = settings
        self._dispatcher = dispatcher
        self._on_started = on_started
        self._gate = gate
        self._lock = threading.RLock()
        self._server: RuntimeServer | None = None
        self._running = False

    @classmethod
    def for_application(
        cls,
        application: object,
        settings: RuntimeSettings,
        *,
        on_started: Callable[[], None] | None = None,
        thread_name: str = "runtime-application",
        max_workers: int = 1,
        runtime_context: bool = False,
        gate: AbstractRuntimeGate | None = None,
    ) -> Runtime:
        """Runtime serving the public methods of one application object.

        max_workers > 1 lets requests run concurrently; runtime_context passes
        the caller's SO_PEERCRED as the _runtime kwarg (see ApplicationDispatcher).
        """
        dispatcher = ApplicationDispatcher(
            application,
            thread_name=thread_name,
            max_workers=max_workers,
            runtime_context=runtime_context,
        )
        return cls(settings, dispatcher, on_started=on_started, gate=gate)

    @property
    def settings(self) -> RuntimeSettings:
        return self._settings

    @property
    def dispatcher(self) -> AbstractRuntimeDispatcher:
        return self._dispatcher

    def dispatch(self, request: Request) -> Any:
        if self._gate is not None:
            request.bind_caller(self._gate.admit(request))
        return self._dispatcher.dispatch(request)

    def run(self) -> None:
        socket_path = self._settings.socket_path
        LOGGER.info("Starting runtime: socket=%s maximum_message_bytes=%s", socket_path, self._settings.max_message_bytes)
        if self._gate is None:
            LOGGER.warning("Runtime has no gate: whoever reaches the socket may call every method: socket=%s", socket_path)
        with self._lock:
            if self._running:
                raise RuntimeError("Runtime server is already running")

            socket_path.parent.mkdir(parents=True, exist_ok=True)

            if socket_path.exists() or socket_path.is_symlink():
                if not self._left_by_a_dead_process(socket_path):
                    raise FileExistsError(
                        f"Socket path already exists: {socket_path}. Check whether another runtime is running."
                    )
                # A killed process cannot delete its socket; without this it would never start again.
                LOGGER.warning("Deleting the socket of a dead runtime: socket=%s", socket_path)
                socket_path.unlink()

            self._server = RuntimeServer(str(socket_path), self, self._settings.max_message_bytes)
            if self._settings.socket_group is not None:
                os.chown(socket_path, -1, grp.getgrnam(self._settings.socket_group).gr_gid)
            os.chmod(socket_path, self._settings.socket_mode)
            socket_inode = socket_path.stat().st_ino
            self._running = True

        old_handlers: dict[int, Any] = {}
        if threading.current_thread() is threading.main_thread():
            def handle_signal(signum: int, frame: Any) -> None:
                threading.Thread(target=self.stop, daemon=True, name="runtime-stop").start()

            for signum in (signal.SIGINT, signal.SIGTERM):
                old_handlers[signum] = signal.getsignal(signum)
                signal.signal(signum, handle_signal)

        try:
            LOGGER.info("Runtime listening at %s", socket_path)
            if self._on_started is not None:
                self._on_started()
            self._server.serve_forever(poll_interval=0.2)
        finally:
            with self._lock:
                self._running = False
                if self._server is not None:
                    self._server.server_close()
                self._server = None

            self._dispatcher.shutdown(wait=True)

            try:
                st = socket_path.lstat()
                if stat.S_ISSOCK(st.st_mode) and st.st_ino == socket_inode:
                    socket_path.unlink()
            except FileNotFoundError:
                pass

            LOGGER.info("Runtime stopped: socket=%s", socket_path)
            for signum, previous in old_handlers.items():
                signal.signal(signum, previous)

    @staticmethod
    def _left_by_a_dead_process(path: Path) -> bool:
        """Only a refused connection proves that nobody listens there."""
        if not stat.S_ISSOCK(path.lstat().st_mode):
            return False
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(1)
            try:
                client.connect(str(path))
            except ConnectionRefusedError:
                return True
            except OSError:
                return False
        return False

    def stop(self) -> None:
        LOGGER.info("Stopping runtime: socket=%s", self._settings.socket_path)
        with self._lock:
            server = self._server if self._running else None
        if server is not None:
            server.shutdown()
