"""Errors of lib.authorization."""


class Refused(Exception):
    """A document or a request was refused; code is one of the contract's codes."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


class ConfigurationInvalid(ValueError):
    """The server's rules or key registry are wrong: the service must not start."""
