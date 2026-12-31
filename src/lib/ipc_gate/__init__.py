"""The gate of the runtimes: who may call which command over a Unix socket.

Rules, keys, bans and grants are files of the IPC office (agents_ipc_office);
the shapes and the order of the decision are those of AUTHORIZATION_CONTRACT.md.
"""

from .call_attestor import CallAttestor
from .ipc_gate import IpcGate
from .requested_resource import payload_sha256, requested_resource

__all__ = ["CallAttestor", "IpcGate", "payload_sha256", "requested_resource"]
