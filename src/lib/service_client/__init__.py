"""Sealed GraphQL requests to the Node.js services.

The caller picks one of the ready requests (announcement_, forum_, mail_, memory_, metrica_ and office_requests);
nobody sends a GraphQL text of their own. The service works out action and resource itself and
refuses a request whose seal names others.
"""

from . import announcement_requests, forum_requests, mail_requests, memory_requests, metrica_requests, office_requests
from .errors import ServiceError
from .explain import explain
from .service_client import SEAL_HEADER, ServiceClient
from .service_request import ServiceRequest

__all__ = ["SEAL_HEADER", "ServiceClient", "ServiceError", "ServiceRequest", "announcement_requests", "explain", "forum_requests",
           "mail_requests", "memory_requests", "metrica_requests", "office_requests"]
