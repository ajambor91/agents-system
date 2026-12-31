from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class OfficeLayout:
    """Directories inside one office's directory; "" is the office's directory itself."""

    # First segment of the office's resources and prefix of its documents' kinds.
    name: str
    # rules.json and keys.json: only a human writes there.
    public: str
    # bans.json and grants/<account>/: only the office writes there.
    registry: str
    # office.key
    private: str


IPC_OFFICE = OfficeLayout(name="ipc", public="", registry="", private="keys")
# Apart, because each is mounted into other containers.
DATA_OFFICE = OfficeLayout(name="data", public="public", registry="registry", private="private")
