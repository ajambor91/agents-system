from __future__ import annotations

from datetime import datetime
import hashlib
import json
from typing import Any, Mapping

from ..models import Label


class LabelsHelper:

    def __new__(cls):
        raise Exception("Static only class, cannot create")

    @staticmethod
    def create_label_from(
        *,
        app_name: str,
        kind: str,
        service_name: str,
        definition: Mapping[str, Any],
        created_at: datetime | str | None = None,
        updated_at: datetime | str | None = None
    ) -> Label:
        """Build a label; the hashkey depends only on app, kind, name and definition."""

        if not isinstance(created_at, datetime):
            created_at = (
                datetime.fromisoformat(created_at)
                if created_at else datetime.now()
            )

        if not isinstance(updated_at, datetime):
            updated_at = (
                datetime.fromisoformat(updated_at)
                if updated_at else created_at
            )

        return Label(
            app_name=app_name,
            kind=kind,
            service_name=service_name,
            created_at=created_at,
            updated_at=updated_at,
            hashkey=LabelsHelper.create_hashkey(
                app_name=app_name,
                kind=kind,
                service_name=service_name,
                definition=definition,
            )
        )

    @staticmethod
    def create_hashkey(
        *,
        app_name: str,
        kind: str,
        service_name: str,
        definition: Mapping[str, Any]
    ) -> str:
        canonical = json.dumps(definition, sort_keys=True, separators=(",", ":"), default=str)
        hashkey_str = f"{app_name}:{kind}:{service_name}:{canonical}"
        return hashlib.sha256(hashkey_str.encode("utf-8")).hexdigest()

    @staticmethod
    def is_same_owner(source: Label, compare: Label) -> bool:
        return (
            source.app_name == compare.app_name
            and source.kind == compare.kind
            and source.service_name == compare.service_name
        )

    @staticmethod
    def compare_labels(source: Label, compare: Label) -> bool:
        """True when both labels describe the same unit with the same definition."""
        return LabelsHelper.is_same_owner(source, compare) and source.hashkey == compare.hashkey
