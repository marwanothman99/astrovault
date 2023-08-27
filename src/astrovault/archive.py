"""Archive locations and moving products into and out of the archive.

Capacity is exact integer bytes. Archiving re-reads the location inside
the write transaction and refuses when ``used + size > capacity`` — there
is no partial archive and no rounding. A location that fills exactly
becomes ``full``; withdrawing an archived product frees its bytes and a
full location returns to ``active``. Withdrawing keeps the last archive
location on the product row as history; capacity accounting counts only
products currently in ``archived`` status (see the reconciliation in
:mod:`astrovault.archive_reports`).
"""

from __future__ import annotations

from astrovault import validation as v
from astrovault.declarations import (
    ARCHIVE_LOCATION_STATUSES,
    ARCHIVE_LOCATION_TRANSITIONS,
    ARCHIVE_MEDIA,
    PRODUCT_TRANSITIONS,
)
from astrovault.errors import ConflictError
from astrovault.registry_common import (
    Page,
    check_transition,
    ensure_absent,
    list_entities,
    now_text,
    set_status,
)
from astrovault.store import Row, Store

MAX_CAPACITY_BYTES = 10**18


def enrich_location(row: Row) -> Row:
    row["free_bytes"] = int(row["capacity_bytes"]) - int(row["used_bytes"])
    return row


def create_archive_location(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    medium: str,
    capacity_bytes: int,
    notes: str = "",
) -> Row:
    actor = v.require_actor(actor)
    code = v.require_code(code)
    name = v.require_text(name, "name")
    medium = v.require_choice(medium, ARCHIVE_MEDIA, "medium")
    capacity_bytes = v.require_int(
        capacity_bytes, "capacity_bytes", minimum=1, maximum=MAX_CAPACITY_BYTES
    )
    notes = v.optional_text(notes, "notes")
    with store.transaction():
        ensure_absent(store, "archive_locations", code, "archive_location")
        stamp = now_text()
        store.conn.execute(
            "INSERT INTO archive_locations(code, name, medium, capacity_bytes, "
            "used_bytes, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 0, 'active', ?, ?, ?)",
            (code, name, medium, capacity_bytes, notes, stamp, stamp),
        )
        store.audit(
            actor,
            "archive_location.create",
            "archive_location",
            code,
            {"medium": medium, "capacity_bytes": capacity_bytes},
        )
        return enrich_location(store.fetch("archive_locations", code, "archive_location"))


def get_archive_location(store: Store, code: str) -> Row:
    return enrich_location(
        store.fetch("archive_locations", v.require_code(code), "archive_location")
    )


def list_archive_locations(
    store: Store, *, medium: str | None = None, page: Page | None = None
) -> tuple[list[Row], int]:
    if medium is not None:
        medium = v.require_choice(medium, ARCHIVE_MEDIA, "medium")
    rows, total = list_entities(
        store,
        "archive_locations",
        statuses=ARCHIVE_LOCATION_STATUSES,
        search_columns=("code", "name"),
        page=page,
        equality=("medium", medium),
    )
    return [enrich_location(row) for row in rows], total


def _guard_location_retire(store: Store, location: Row, status: str) -> None:
    if status != "retired":
        return
    held = store.query_one(
        "SELECT COUNT(*) AS n, COALESCE(SUM(size_bytes), 0) AS bytes FROM data_products "
        "WHERE archive_location_code = ? AND status = 'archived'",
        (location["code"],),
    )
    if held and int(held["n"]) > 0:
        raise ConflictError(
            f"archive location {location['code']} still holds {held['n']} archived "
            f"product(s) ({held['bytes']} bytes); withdraw or move them first",
            code="archive_location_in_use",
        )


def set_archive_location_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    row = set_status(
        store,
        actor=actor,
        table="archive_locations",
        label="archive_location",
        code=code,
        status=status,
        statuses=ARCHIVE_LOCATION_STATUSES,
        transitions=ARCHIVE_LOCATION_TRANSITIONS,
        audit_action="archive_location.status",
        guard=_guard_location_retire,
    )
    return enrich_location(row)


def archive_product(store: Store, *, actor: str, code: str, location_code: str) -> Row:
    """validated -> archived at a location, capacity checked in-transaction."""
    actor = v.require_actor(actor)
    code = v.require_code(code)
    location_code = v.require_code(location_code, "location_code")
    with store.transaction():
        product = store.fetch("data_products", code, "product")
        check_transition(str(product["status"]), "archived", PRODUCT_TRANSITIONS, "product")
        location = store.fetch("archive_locations", location_code, "archive_location")
        if location["status"] != "active":
            raise ConflictError(
                f"archive location {location_code} is {location['status']}; "
                "products archive only to active locations",
                code="archive_location_not_active",
            )
        size = int(product["size_bytes"])
        used = int(location["used_bytes"])
        capacity = int(location["capacity_bytes"])
        if used + size > capacity:
            raise ConflictError(
                f"archiving {code} ({size} bytes) would bring {location_code} to "
                f"{used + size} of {capacity} bytes ({capacity - used} free)",
                code="archive_capacity_exceeded",
            )
        stamp = now_text()
        new_used = used + size
        store.conn.execute(
            "UPDATE data_products SET status = 'archived', archive_location_code = ?, "
            "archived_at = ?, updated_at = ? WHERE code = ?",
            (location_code, stamp, stamp, code),
        )
        store.conn.execute(
            "UPDATE archive_locations SET used_bytes = ?, "
            "status = CASE WHEN ? = capacity_bytes THEN 'full' ELSE status END, "
            "updated_at = ? WHERE code = ?",
            (new_used, new_used, stamp, location_code),
        )
        store.audit(
            actor,
            "product.archive",
            "product",
            code,
            {"location": location_code, "size_bytes": size, "used_bytes": new_used},
        )
        return store.fetch("data_products", code, "product")


def withdraw_product(store: Store, *, actor: str, code: str, reason: str = "") -> Row:
    """Withdraw a product; an archived product frees its location bytes."""
    actor = v.require_actor(actor)
    code = v.require_code(code)
    reason = v.optional_text(reason, "reason")
    with store.transaction():
        product = store.fetch("data_products", code, "product")
        check_transition(str(product["status"]), "withdrawn", PRODUCT_TRANSITIONS, "product")
        freed = 0
        location_code = product["archive_location_code"]
        if product["status"] == "archived" and location_code:
            location = store.fetch("archive_locations", str(location_code), "archive_location")
            freed = int(product["size_bytes"])
            used = int(location["used_bytes"])
            if used < freed:
                raise ConflictError(
                    f"archive location {location_code} records {used} used bytes but "
                    f"product {code} alone is {freed}; run archive verify",
                    code="archive_accounting_mismatch",
                )
            store.conn.execute(
                "UPDATE archive_locations SET used_bytes = ?, "
                "status = CASE WHEN status = 'full' THEN 'active' ELSE status END, "
                "updated_at = ? WHERE code = ?",
                (used - freed, now_text(), location_code),
            )
        store.conn.execute(
            "UPDATE data_products SET status = 'withdrawn', updated_at = ? WHERE code = ?",
            (now_text(), code),
        )
        store.audit(
            actor,
            "product.withdraw",
            "product",
            code,
            {"from": product["status"], "freed_bytes": freed, "reason": reason},
        )
        return store.fetch("data_products", code, "product")
