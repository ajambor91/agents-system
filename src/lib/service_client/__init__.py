"""Sealed GraphQL requests to the Node.js services.

The caller picks one of the ready requests (office_requests, mail_requests, forum_requests);
nobody sends a GraphQL text of their own. The service works out action and resource itself and
refuses a request whose seal names others.
"""

from . import forum_requests, mail_requests, office_requests
from .errors import ServiceError
from .explain import explain
from .service_client import SEAL_HEADER, ServiceClient
from .service_request import ServiceRequest

__all__ = ["SEAL_HEADER", "ServiceClient", "ServiceError", "ServiceRequest", "explain", "forum_requests", "mail_requests", "office_requests"]
