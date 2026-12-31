"""Threading Unix stream server bound to one runtime."""

from __future__ import annotations

import socketserver
from typing import Any

from .models.runtime_settings import DEFAULT_MAX_MESSAGE_BYTES
from .runtime_request_handler import RuntimeRequestHandler


class RuntimeServer(socketserver.ThreadingUnixStreamServer):
    """runtime: any object with dispatch(request); the handler calls it per request."""

    daemon_threads = True
    allow_reuse_address = False
    # The default of 5 refuses clients (EAGAIN) that connect at the same moment.
    request_queue_size = 128

    def __init__(self, path: str, runtime: Any, max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES) -> None:
        self.runtime = runtime
        self.MAX_MESSAGE_BYTES = max_message_bytes
        super().__init__(path, RuntimeRequestHandler)
