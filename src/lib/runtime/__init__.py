"""Runtime engine shared by the runtime processes.

Every process (the shared runtime and each root runtime) keeps its own
runtime/ package and builds a Runtime from its Configuration; only the
dispatcher differs. A Runtime serves newline-terminated JSON requests on a
Unix socket and answers each with a Response carrying the request_id.
"""

from .abstract import AbstractRuntimeDispatcher
from .application_dispatcher import ApplicationDispatcher
from .consts import MAIN_RUNTIME, RUNTIME_SOCKET_VARIABLES
from .exceptions import RuntimeDispatchError, RuntimeProtocolError
from .models import PeerCredentials, Request, Response, RuntimeSettings
from .request_executor import RequestExecutor
from .runtime import Runtime
from .runtime_request_handler import RuntimeRequestHandler
from .runtime_server import RuntimeServer

__all__ = [
    "AbstractRuntimeDispatcher",
    "ApplicationDispatcher",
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
]
