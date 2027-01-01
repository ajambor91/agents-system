from __future__ import annotations


class CommandError(ValueError):
    """Wrong use of a command; the message is for whoever typed it."""
