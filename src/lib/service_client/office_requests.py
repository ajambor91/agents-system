"""Requests to the data office (authorization_officium)."""
from __future__ import annotations

from .service_request import ServiceRequest

SERVICE = "authorization_officium"
APPLICATIONS = "data/office/applications"
RIGHTS = "data/office/rights"
CATALOG = "data/catalog"

_BAN = "banId subject actions resource reason"
_GRANT = "grantId subject actions resource scope requestId overrides iat exp"
_ROOM = "place purpose retentionHours state openedBy"
_APPLICATION = ("id account actions resource scope days reason state createdAt expiresAt decidedAt note lifts grantId "
                f"bans {{ {_BAN} }}")


def applications(account: str | None = None) -> ServiceRequest:
    """account None: everybody's, for the human."""
    return ServiceRequest(SERVICE, "read", _under(APPLICATIONS, account),
                          f"query($account: String) {{ applications(account: $account) {{ {_APPLICATION} }} }}", {"account": account})


def rights(account: str | None = None) -> ServiceRequest:
    return ServiceRequest(
        SERVICE, "read", _under(RIGHTS, account),
        f"query($account: String) {{ rights(account: $account) {{ grants {{ {_GRANT} }} dead {{ grantId account code }} bans {{ {_BAN} }} }} }}",
        {"account": account})


def apply(account: str, *, actions: list[str], resource: str, scope: str, days: int, reason: str) -> ServiceRequest:
    return ServiceRequest(
        SERVICE, "append", _under(APPLICATIONS, account),
        "mutation($actions: [String!]!, $resource: String!, $scope: String!, $days: Int!, $reason: String!) "
        f"{{ apply(actions: $actions, resource: $resource, scope: $scope, days: $days, reason: $reason) {{ {_APPLICATION} }} }}",
        {"actions": actions, "resource": resource, "scope": scope, "days": days, "reason": reason})


def collect(account: str, application_id: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "change", _under(APPLICATIONS, account),
                          f"mutation($id: ID!) {{ collect(id: $id) {{ {_APPLICATION} }} }}", {"id": application_id})


def approve(application_id: str, lifts: list[str]) -> ServiceRequest:
    return ServiceRequest(SERVICE, "manage", APPLICATIONS,
                          f"mutation($id: ID!, $lifts: [String!]!) {{ approve(id: $id, lifts: $lifts) {{ {_APPLICATION} }} }}",
                          {"id": application_id, "lifts": lifts})


def reject(application_id: str, note: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "manage", APPLICATIONS,
                          f"mutation($id: ID!, $note: String!) {{ reject(id: $id, note: $note) {{ {_APPLICATION} }} }}",
                          {"id": application_id, "note": note})


def grant(account: str, *, actions: list[str], resource: str, scope: str, days: int, lifts: list[str]) -> ServiceRequest:
    return ServiceRequest(
        SERVICE, "manage", RIGHTS,
        "mutation($account: String!, $actions: [String!]!, $resource: String!, $scope: String!, $days: Int!, $lifts: [String!]!) "
        "{ grant(account: $account, actions: $actions, resource: $resource, scope: $scope, days: $days, lifts: $lifts) "
        f"{{ grant {{ {_GRANT} }} stillBanned {{ {_BAN} }} }} }}",
        {"account": account, "actions": actions, "resource": resource, "scope": scope, "days": days, "lifts": lifts})


def revoke(grant_id: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "manage", RIGHTS, "mutation($grantId: ID!) { revoke(grantId: $grantId) }", {"grantId": grant_id})


def ban(account: str, *, actions: list[str], resource: str, reason: str) -> ServiceRequest:
    return ServiceRequest(
        SERVICE, "manage", RIGHTS,
        "mutation($account: String!, $actions: [String!]!, $resource: String!, $reason: String!) "
        f"{{ ban(account: $account, actions: $actions, resource: $resource, reason: $reason) {{ {_BAN} }} }}",
        {"account": account, "actions": actions, "resource": resource, "reason": reason})


def unban(ban_id: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "manage", RIGHTS, "mutation($banId: ID!) { unban(banId: $banId) }", {"banId": ban_id})


def open_room(place: str, *, purpose: str, hours: int) -> ServiceRequest:
    """Opens a room, or changes what is said about one. For a human, or an agent given the right to data/catalog."""
    return ServiceRequest(
        SERVICE, "append", f"{CATALOG}/{place}",
        "mutation($place: ID!, $purpose: String!, $retentionHours: Int!) "
        f"{{ openRoom(place: $place, purpose: $purpose, retentionHours: $retentionHours) {{ {_ROOM} }} }}",
        {"place": place, "purpose": purpose, "retentionHours": hours})


def close_room(place: str) -> ServiceRequest:
    return ServiceRequest(SERVICE, "change", f"{CATALOG}/{place}", f"mutation($place: ID!) {{ closeRoom(place: $place) {{ {_ROOM} }} }}", {"place": place})


def _under(branch: str, account: str | None) -> str:
    return branch if account is None else f"{branch}/{account}"
