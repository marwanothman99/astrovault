"""Read side of the audit trail."""

from __future__ import annotations

import json

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.store import Row, Store


def _bound(value: str | None, field: str) -> str | None:
    """A validated UTC bound in the stored timestamp format, or None."""
    return v.format_datetime(v.parse_datetime(value, field)) if value else None


def list_audit(
    store: Store,
    *,
    actor: str | None = None,
    entity: str | None = None,
    entity_id: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    rows, total = rc.paged_table(
        store,
        "audit_log",
        where=(
            "WHERE (:actor IS NULL OR actor = :actor) "
            "AND (:entity IS NULL OR entity = :entity) "
            "AND (:entity_id IS NULL OR entity_id = :entity_id) "
            "AND (:since IS NULL OR created_at >= :since) "
            "AND (:until IS NULL OR created_at <= :until)"
        ),
        params={
            "actor": v.optional_text(actor, "actor", max_length=200) or None,
            "entity": v.optional_text(entity, "entity", max_length=100) or None,
            "entity_id": v.optional_text(entity_id, "entity_id", max_length=200) or None,
            "since": _bound(since, "since"),
            "until": _bound(until, "until"),
        },
        order_by="id DESC",
        limit=limit,
        offset=offset,
    )
    for row in rows:
        row["detail"] = json.loads(str(row["detail"]))
    return rows, total
