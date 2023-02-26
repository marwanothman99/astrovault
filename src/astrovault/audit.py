"""Read side of the audit trail."""

from __future__ import annotations

import json

from astrovault.registry_common import page_bounds
from astrovault.store import Row, Store
from astrovault.validation import optional_text


def list_audit(
    store: Store,
    *,
    actor: str | None = None,
    entity: str | None = None,
    entity_id: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    limit, offset = page_bounds(limit, offset)
    actor = optional_text(actor, "actor", max_length=200) or None
    entity = optional_text(entity, "entity", max_length=100) or None
    entity_id = optional_text(entity_id, "entity_id", max_length=200) or None
    where = (
        "WHERE (:actor IS NULL OR actor = :actor) "
        "AND (:entity IS NULL OR entity = :entity) "
        "AND (:entity_id IS NULL OR entity_id = :entity_id)"
    )
    params = {"actor": actor, "entity": entity, "entity_id": entity_id}
    count = store.conn.execute(
        f"SELECT COUNT(*) AS n FROM audit_log {where}",  # noqa: S608
        params,
    ).fetchone()
    rows = [
        dict(row)
        for row in store.conn.execute(
            f"SELECT * FROM audit_log {where} ORDER BY id DESC "  # noqa: S608
            "LIMIT :limit OFFSET :offset",
            {**params, "limit": limit, "offset": offset},
        ).fetchall()
    ]
    for row in rows:
        row["detail"] = json.loads(str(row["detail"]))
    return rows, int(count["n"])
