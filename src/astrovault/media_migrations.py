"""Media migration: moving every copy off an aging archive location.

Planning snapshots the copies and bytes at the source; with a policy
named, the source must actually be due for refresh under that policy
(unless ``--force`` records an operator override). Execution is
segregated — the executor must differ from the planner — and moves
copy records in batches, each batch one transaction that charges the
destination, frees the source, repoints the copy (and, for a primary
copy, the product's archive location), and persists progress. A
batch that cannot finish (destination capacity, a copy already at
the destination, destination no longer active) moves what it can,
marks the migration ``failed`` with the reason, and returns a
partial answer; re-running execute after fixing the cause resumes
from the persisted progress, never re-moving a moved copy. Only one
open migration per source location may exist, so two plans cannot
race the same copies. A ``running`` migration is a crashed executor:
resume it, do not cancel it.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_text as vt
from astrovault.archive import adjust_used_bytes, require_active_location
from astrovault.declarations_registry import (
    MEDIA_MIGRATION_OPEN_STATUSES,
    MEDIA_MIGRATION_STATUSES,
    MEDIA_MIGRATION_TRANSITIONS,
)
from astrovault.errors import conflict, refuse, state
from astrovault.registry_shapes import inserter, read_shapes
from astrovault.store import Row, Store
from astrovault.validation_dates import add_months, parse_date, utc_now
from astrovault.validation_numbers import require_int

_insert = inserter("media_migrations", "media_migration")

get_migration, list_migrations = read_shapes(
    "media_migrations",
    "media_migration",
    MEDIA_MIGRATION_STATUSES,
    ("code",),
    filters=(
        ("from_location_code", None),
        ("to_location_code", None),
        ("policy_code", None),
    ),
)


def plan_migration(
    store: Store,
    *,
    actor: str,
    code: str,
    from_location_code: str,
    to_location_code: str,
    policy_code: str | None = None,
    force: bool = False,
    notes: str = "",
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    from_location_code = vt.require_code(from_location_code, "from_location_code")
    to_location_code = vt.require_code(to_location_code, "to_location_code")
    policy_code = vt.optional_code(policy_code, "policy_code")
    notes = vt.optional_text(notes, "notes")
    if from_location_code == to_location_code:
        raise refuse(
            "same_location",
            f"media migration source and destination are both {from_location_code}",
        )
    with store.transaction():
        store.fetch("archive_locations", from_location_code, "archive_location")
        destination = store.fetch("archive_locations", to_location_code, "archive_location")
        require_active_location(destination, "media migrates only to active locations")
        open_row = store.query_one(
            "SELECT code FROM media_migrations WHERE from_location_code = ? "  # noqa: S608
            f"AND status IN ({', '.join('?' for _ in MEDIA_MIGRATION_OPEN_STATUSES)})",
            (from_location_code, *MEDIA_MIGRATION_OPEN_STATUSES),
        )
        if open_row is not None:
            raise conflict(
                "media_migration_open_exists",
                f"migration {open_row['code']} is already open from "
                f"{from_location_code}; finish or cancel it first",
            )
        if policy_code is not None and not force:
            policy = store.fetch("preservation_policies", policy_code, "preservation_policy")
            source = store.fetch("archive_locations", from_location_code, "archive_location")
            created = parse_date(str(source["created_at"])[:10], "created_at")
            due_on = add_months(created, int(policy["media_refresh_years"]) * 12)
            if utc_now().date() < due_on:
                raise conflict(
                    "media_not_due_for_refresh",
                    f"location {from_location_code} is not due for refresh under "
                    f"policy {policy_code} until {due_on.isoformat()}; "
                    "pass --force to migrate anyway",
                )
        snapshot = store.query_one(
            "SELECT COUNT(*) AS copies, COALESCE(SUM(size_bytes), 0) AS bytes "
            "FROM product_copies WHERE archive_location_code = ?",
            (from_location_code,),
        )
        assert snapshot is not None  # noqa: S101
        return _insert(
            store,
            {
                "code": code,
                "from_location_code": from_location_code,
                "to_location_code": to_location_code,
                "policy_code": policy_code,
                "status": "planned",
                "planned_copies": int(snapshot["copies"]),
                "planned_bytes": int(snapshot["bytes"]),
                "planned_by": actor,
                "notes": notes,
            },
            actor,
            **{
                "from": from_location_code,
                "to": to_location_code,
                "planned_copies": int(snapshot["copies"]),
                "planned_bytes": int(snapshot["bytes"]),
                "forced": force,
            },
        )


def _set_migration(
    store: Store,
    code: str,
    actor: str,
    action: str,
    values: dict[str, object],
    detail: dict[str, object] | None = None,
) -> Row:
    """Update a migration row and audit the transition, returning it fresh."""
    rc.update_row(store, "media_migrations", code, values)
    store.audit_action(actor, action, code, detail or {})
    return store.fetch("media_migrations", code, "media_migration")


def _fail(store: Store, *, actor: str, code: str, reason: str) -> dict[str, object]:
    """Persist a failed execution (progress kept) and report partially."""
    with store.transaction():
        migration = store.fetch("media_migrations", code, "media_migration")
        row = _set_migration(
            store,
            code,
            actor,
            "media_migration.failed",
            {
                "status": "failed",
                "failure_reason": reason,
                "executed_by": actor,
                "started_at": migration["started_at"] or rc.now_text(),
            },
            {"reason": reason, "products_moved": int(migration["products_moved"])},
        )
    return {**row, "ok": False}


def execute_migration(
    store: Store, *, actor: str, code: str, batch_size: int = 100
) -> dict[str, object]:
    """Execute or resume a media migration in persisted batches."""
    actor, code = vt.require_actor_code(actor, code)
    batch_size = require_int(batch_size, "batch_size", minimum=1, maximum=10_000)
    with store.transaction():
        migration = store.fetch("media_migrations", code, "media_migration")
        vt.require_segregated(
            actor,
            migration["planned_by"],
            "media_migration_segregation",
            f"migration {code} was planned by {migration['planned_by']}; "
            "a different actor must execute it",
        )
        if migration["status"] not in ("planned", "failed", "running"):
            raise state(
                "invalid_transition",
                f"media migration cannot move from {migration['status']} to running",
            )
        rc.update_row(
            store,
            "media_migrations",
            code,
            status="running",
            executed_by=actor,
            started_at=migration["started_at"] or rc.now_text(),
            failure_reason="",
        )
        store.audit_action(actor, "media_migration.execute", code)
    while True:
        outcome = _execute_batch(store, actor=actor, code=code, batch_size=batch_size)
        if outcome is not None:
            return outcome


def _execute_batch(
    store: Store, *, actor: str, code: str, batch_size: int
) -> dict[str, object] | None:
    """One batch transaction; None means more batches may follow."""
    moved = 0
    moved_bytes = 0
    failure: str | None = None
    with store.transaction():
        migration = store.fetch("media_migrations", code, "media_migration")
        source = store.fetch(
            "archive_locations", str(migration["from_location_code"]), "archive_location"
        )
        destination = store.fetch(
            "archive_locations", str(migration["to_location_code"]), "archive_location"
        )
        copies = store.query(
            "SELECT * FROM product_copies WHERE archive_location_code = ? " "ORDER BY id LIMIT ?",
            (migration["from_location_code"], batch_size),
        )
        if not copies:
            rc.update_row(
                store,
                "media_migrations",
                code,
                status="completed",
                finished_at=rc.now_text(),
                failure_reason="",
            )
            store.audit_action(
                actor,
                "media_migration.completed",
                code,
                products_moved=int(migration["products_moved"]),
                bytes_moved=int(migration["bytes_moved"]),
            )
            return {**store.fetch("media_migrations", code, "media_migration"), "ok": True}
        if destination["status"] != "active":
            failure = f"destination {destination['code']} is {destination['status']}, not active"
        else:
            for copy in copies:
                clash = store.query_one(
                    "SELECT copy_role FROM product_copies WHERE product_code = ? "
                    "AND archive_location_code = ?",
                    (copy["product_code"], destination["code"]),
                )
                if clash is not None:
                    failure = (
                        f"product {copy['product_code']} already has a "
                        f"{clash['copy_role']} copy at {destination['code']}"
                    )
                    break
                size = int(copy["size_bytes"])
                if int(destination["used_bytes"]) + size > int(destination["capacity_bytes"]):
                    failure = (
                        f"destination {destination['code']} has "
                        f"{int(destination['capacity_bytes']) - int(destination['used_bytes'])} "
                        f"bytes free, copy of {copy['product_code']} needs {size}"
                    )
                    break
                adjust_used_bytes(store, destination, size)
                adjust_used_bytes(store, source, -size)
                store.conn.execute(
                    "UPDATE product_copies SET archive_location_code = ?, "
                    "updated_at = ? WHERE id = ?",
                    (destination["code"], rc.now_text(), copy["id"]),
                )
                if copy["copy_role"] == "primary":
                    rc.update_row(
                        store,
                        "data_products",
                        str(copy["product_code"]),
                        archive_location_code=str(destination["code"]),
                    )
                moved += 1
                moved_bytes += size
        if moved:
            rc.update_row(
                store,
                "media_migrations",
                code,
                products_moved=int(migration["products_moved"]) + moved,
                bytes_moved=int(migration["bytes_moved"]) + moved_bytes,
            )
    if failure is not None:
        return _fail(store, actor=actor, code=code, reason=failure)
    return None


def cancel_migration(store: Store, *, actor: str, code: str, reason: str = "") -> Row:
    actor, code = vt.require_actor_code(actor, code)
    reason = vt.optional_text(reason, "reason")
    with store.transaction():
        migration = store.fetch("media_migrations", code, "media_migration")
        rc.check_transition(
            str(migration["status"]), "cancelled", MEDIA_MIGRATION_TRANSITIONS, "media migration"
        )
        return _set_migration(
            store,
            code,
            actor,
            "media_migration.cancel",
            {"status": "cancelled"},
            {"from": migration["status"], "reason": reason},
        )
