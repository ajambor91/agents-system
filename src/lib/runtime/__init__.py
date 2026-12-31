"""Runtime engine shared by the runtime processes.

Every process (the shared runtime and each root runtime) keeps its own
runtime/ package and builds a Runtime from its Configuration; only the
dispatcher differs. A Runtime serves newline-terminated JSON requests on a
Unix socket and answers each with a Response carrying the request_id.
"""

from .abstract import AbstractRuntimeDispatcher, AbstractRuntimeGate
from .application_dispatcher import ApplicationDispatcher
from .consts import LOCAL_RUNTIME, MAIN_RUNTIME, RUNTIME_SOCKET_VARIABLES
from .current_caller import calling, current_caller
from .exceptions import RuntimeDispatchError, RuntimeProtocolError
from .models import CallForwarder, Caller, PeerCredentials, Request, Response, RuntimeSettings
from .request_executor import RequestExecutor
from .runtime import Runtime
from .runtime_request_handler import RuntimeRequestHandler
from .runtime_server import RuntimeServer

__all__ = [
    "AbstractRuntimeDispatcher",
    "AbstractRuntimeGate",
    "ApplicationDispatcher",
    "CallForwarder",
    "Caller",
    "LOCAL_RUNTIME",
    "MAIN_RUNTIME",
    "PeerCredentials",
    "RUNTIME_SOCKET_VARIABLES",
    "Request",
    "RequestExecutor",
    "Response",
    "Runtime",
    "RuntimeDispatchError",
    "RuntimeProtocolError",
    "RuntimeRequestHandler",
    "RuntimeServer",
    "RuntimeSettings",
    "calling",
    "current_caller",
]
