"""Socket settings of one runtime process."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_MAX_MESSAGE_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class RuntimeSettings:
    """Where a runtime listens and who may connect.

    socket_group: group given to the socket, so a root runtime can be called
    by the system user's processes; None keeps the process's own group.
    """

    socket_path: Path
    socket_group: str | None = None
    socket_mode: int = 0o660
    max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES

    @classmethod
    def from_configuration(
        cls,
        configuration: Any,
        socket_variable: str,
        *,
        share_with_user_group: bool = False,
        socket_mode: int = 0o660,
    ) -> RuntimeSettings:
        """Read the socket path from the named Configuration variable.

        share_with_user_group gives the socket to USER_GROUP; socket_mode sets
        its permissions (0o666 lets every local account connect, for runtimes
        that identify callers by SO_PEERCRED); message size comes from
        MAX_MESSAGE_BYTES_BASE * MAX_MESSAGE_BYTES_MULTIPLIER.
        """
        settings = type(configuration)
        max_message_bytes = int(settings.MAX_MESSAGE_BYTES_BASE) * int(settings.MAX_MESSAGE_BYTES_MULTIPLIER)
        return cls(
            socket_path=Path(getattr(settings, socket_variable)),
            socket_group=settings.USER_GROUP if share_with_user_group else None,
            socket_mode=socket_mode,
            max_message_bytes=max_message_bytes if max_message_bytes > 0 else DEFAULT_MAX_MESSAGE_BYTES,
        )

    @classmethod
    def for_runtime(
        cls,
        configuration: Any,
        runtime_name: str,
        *,
        share_with_user_group: bool = False,
        socket_mode: int = 0o660,
    ) -> RuntimeSettings:
        """Settings of a runtime named in the modules manifest, e.g. "agents_data_backend"."""
        from ..consts import RUNTIME_SOCKET_VARIABLES

        return cls.from_configuration(
            configuration,
            RUNTIME_SOCKET_VARIABLES[runtime_name],
            share_with_user_group=share_with_user_group,
            socket_mode=socket_mode,
        )
