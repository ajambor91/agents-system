"""Read newline-terminated JSON requests and answer each with a Response."""

from __future__ import annotations

import json
import logging
import select
import socketserver

from .exceptions import RuntimeDispatchError, RuntimeProtocolError
from .models import PeerCredentials, Request, Response

LOGGER = logging.getLogger(__name__)


class RuntimeRequestHandler(socketserver.StreamRequestHandler):
    MAX_MESSAGE_BYTES = 1024 * 1024
    IDLE_TIMEOUT_SECONDS = 15

    def handle(self) -> None:
        self.MAX_MESSAGE_BYTES = self.server.MAX_MESSAGE_BYTES
        self.connection.settimeout(self.IDLE_TIMEOUT_SECONDS)
        peer = PeerCredentials.from_socket(self.connection)

        while True:
            request: Request | None = None
            try:
                request = self._read_request()

                if request is None:
                    return

                request.bind_peer(peer)
                request.bind_caller_check(self._caller_gone)
                response = self._process(request)

            except RuntimeProtocolError as exc:
                response = self._error(request, exc.code, exc.details if exc.details else str(exc))

            except RuntimeDispatchError as exc:
                # The request was read: answer it, so the client sees the real failure.
                response = self._error(request, exc.code, str(exc), exc.details)

            except (TimeoutError, OSError):
                return

            except Exception as exc:
                LOGGER.exception("Unhandled runtime request failure")
                response = self._error(request, "INTERNAL_ERROR", str(exc))

            try:
                self._send_response(response)

            except (BrokenPipeError, ConnectionResetError):
                LOGGER.warning("Caller disconnected before its response: request_id=%s", response.request_id)
                return

            except OSError:
                LOGGER.exception("Failed to send runtime response")
                return

    def _caller_gone(self) -> bool:
        """A client that only stopped sending (half-closed) still waits for its response."""
        poller = select.poll()
        poller.register(self.connection, 0)  # hang-ups and errors are always reported
        return any(events & (select.POLLHUP | select.POLLERR) for _, events in poller.poll(0))

    @staticmethod
    def _error(request: Request | None, code: str, message: str, details: object = None) -> Response:
        error = {"code": code, "message": message}
        if details is not None:
            error["details"] = details
        return Response(
            request_id=request.request_id if request is not None else None,
            successful=False,
            result=None,
            error=error,
        )

    def _read_request(self) -> Request | None:
        raw = self.rfile.readline(self.MAX_MESSAGE_BYTES + 1)

        if not raw:
            return None

        if len(raw) > self.MAX_MESSAGE_BYTES:
            raise RuntimeProtocolError("REQUEST_TOO_LARGE", "Request exceeds maximum size")

        if not raw.endswith(b"\n"):
            raise RuntimeProtocolError("INVALID_REQUEST", "Expected newline-terminated JSON")

        try:
            body = json.loads(raw)
        except (ValueError, UnicodeError) as exc:
            raise RuntimeProtocolError("INVALID_JSON", "Invalid JSON request") from exc

        if not isinstance(body, dict):
            raise RuntimeProtocolError("INVALID_REQUEST", "JSON request must be an object")

        try:
            return Request(body)
        except (TypeError, ValueError) as exc:
            raise RuntimeProtocolError("INVALID_REQUEST", str(exc)) from exc

    def _process(self, request: Request) -> Response:
        LOGGER.debug("Processing runtime request: request_id=%s operation=%s", request.request_id, request.operation)
        result = self.server.runtime.dispatch(request)
        LOGGER.debug("Runtime request completed: request_id=%s", request.request_id)
        return Response(request_id=request.request_id, successful=True, result=result)

    def _send_response(self, response: Response) -> None:
        LOGGER.debug("Sending runtime response: request_id=%s successful=%s", response.request_id, response.successful)
        try:
            serialized = json.dumps(response.to_dict(), ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            # Answer anyway: without a response the client only sees a closed socket.
            LOGGER.error("Runtime response is not JSON serializable: request_id=%s error=%s", response.request_id, exc)
            failure = Response(
                request_id=response.request_id,
                successful=False,
                result=None,
                error={"code": "INVALID_RESPONSE", "message": f"Handler returned a value that is not JSON serializable: {exc}"},
            )
            serialized = json.dumps(failure.to_dict(), ensure_ascii=False, allow_nan=False)
        self.wfile.write((serialized + "\n").encode("utf-8"))
        self.wfile.flush()
