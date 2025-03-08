"""Read side of the audit trail."""

from __future__ import annotations

import json
from collections.abc import Mapping

from astrovault.registry_shapes import query_lister
from astrovault.store import Row
from astrovault.validation_dates import (
    format_datetime,
    parse_datetime,
)


def _bound(value: str | None, field: str) -> str | None:
    """A validated UTC bound in the stored timestamp format, or None."""
    return format_datetime(parse_datetime(value, field)) if value else None


def _bounds_extra(
    given: Mapping[str, object],
) -> tuple[str, dict[str, object], frozenset[str], dict[str, object]]:
    return (
        "(:since IS NULL OR created_at >= :since) " "AND (:until IS NULL OR created_at <= :until)",
        {
            "since": _bound(given.get("since"), "since"),  # type: ignore[arg-type]
            "until": _bound(given.get("until"), "until"),  # type: ignore[arg-type]
        },
        frozenset({"since", "until"}),
        {},
    )


def _enrich(row: Row) -> Row:
    row["detail"] = json.loads(str(row["detail"]))
    return row


list_audit = query_lister(
    "*",
    "FROM audit_log",
    "id DESC",
    {
        "actor": ("actor", "text200"),
        "entity": ("entity", "text100"),
        "entity_id": ("entity_id", "text200"),
    },
    enrich=_enrich,
    extra=_bounds_extra,
)
