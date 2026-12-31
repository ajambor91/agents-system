from __future__ import annotations


class ServiceError(Exception):
    """The service refused or did not answer; code is the service's, or SERVICE_UNAVAILABLE, UNKNOWN_OUTCOME."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
