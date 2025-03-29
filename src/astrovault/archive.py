"""Archive locations and moving products into and out of the archive.

Capacity is exact integer bytes. Archiving re-reads the location inside
the write transaction and refuses when ``used + size > capacity`` — there
is no partial archive and no rounding. A location that fills exactly
becomes ``full``; withdrawing an archived product frees its bytes and a
full location returns to ``active``. Withdrawing keeps the last archive
location on the product row as history. Since migration 16 every
archived product also holds a ``primary`` row in the copy ledger
(:mod:`astrovault.copies`); the primary's bytes are the ones charged
here, while replica/offsite copies charge their own locations, so a
location's ``used_bytes`` is its archived primary bytes plus its
non-primary copy bytes (see the reconciliation in
:mod:`astrovault.archive_reports`). Withdrawing removes every copy and
frees every location it charged.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_text as vt
from astrovault.declarations_registry import (
    ARCHIVE_LOCATION_STATUSES,
    ARCHIVE_LOCATION_TRANSITIONS,
    ARCHIVE_MEDIA,
    PRODUCT_TRANSITIONS,
)
from astrovault.errors import conflict
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_int

MAX_CAPACITY_BYTES = 10**18


def enrich_location(row: Row) -> Row:
    row["free_bytes"] = int(row["capacity_bytes"]) - int(row["used_bytes"])
    return row


_insert = inserter("archive_locations", "archive_location", enrich=enrich_location)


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
    actor, code = vt.require_actor_code(actor, code)
    name = vt.require_text(name, "name")
    medium = vt.require_choice(medium, ARCHIVE_MEDIA, "medium")
    capacity_bytes = require_int(
        capacity_bytes, "capacity_bytes", minimum=1, maximum=MAX_CAPACITY_BYTES
    )
    notes = vt.optional_text(notes, "notes")
    return _insert(
        store,
        {
            "code": code,
            "name": name,
            "medium": medium,
            "capacity_bytes": capacity_bytes,
            "used_bytes": 0,
            "status": "active",
            "notes": notes,
        },
        actor,
        medium=medium,
        capacity_bytes=capacity_bytes,
    )


def _guard_location_retire(store: Store, location: Row, status: str) -> None:
    if status != "retired":
        return
    held = store.query_one(
        "SELECT COUNT(*) AS n, COALESCE(SUM(size_bytes), 0) AS bytes FROM product_copies "
        "WHERE archive_location_code = ?",
        (location["code"],),
    )
    if held and int(held["n"]) > 0:
        raise conflict(
            "archive_location_in_use",
            f"archive location {location['code']} still holds {held['n']} product "
            f"copy/copies ({held['bytes']} bytes); withdraw, remove, or migrate "
            "them first",
        )


get_archive_location, list_archive_locations, set_archive_location_status = entity_shapes(
    "archive_locations",
    "archive_location",
    ARCHIVE_LOCATION_STATUSES,
    ARCHIVE_LOCATION_TRANSITIONS,
    ("code", "name"),
    filters=(("medium", ARCHIVE_MEDIA),),
    guard=_guard_location_retire,
    enrich=enrich_location,
)


def require_active_location(location: Row, purpose: str) -> None:
    """Refuse a non-active archive location for ``purpose``."""
    if location["status"] != "active":
        raise conflict(
            "archive_location_not_active",
            f"archive location {location['code']} is {location['status']}; {purpose}",
        )


def require_capacity(location: Row, size: int, subject: str) -> None:
    """Refuse when charging ``size`` bytes would exceed capacity."""
    used = int(location["used_bytes"])
    capacity = int(location["capacity_bytes"])
    if used + size > capacity:
        raise conflict(
            "archive_capacity_exceeded",
            f"{subject} ({size} bytes) would bring {location['code']} to "
            f"{used + size} of {capacity} bytes ({capacity - used} free)",
        )


def adjust_used_bytes(store: Store, location: Row, delta: int) -> int:
    """Charge (or free) ``delta`` bytes at a location, in-transaction.

    The one capacity-accounting write: archiving, copy registration
    and removal, withdrawal, and media migration all move bytes
    through here so the ``full``/``active`` edge and the accounting
    refusals exist once. The caller re-read ``location`` inside the
    write transaction; the returned value is the new ``used_bytes``.
    """
    used = int(location["used_bytes"])
    capacity = int(location["capacity_bytes"])
    new_used = used + delta
    if new_used > capacity:
        raise conflict(
            "archive_capacity_exceeded",
            f"archive location {location['code']} would hold {new_used} of "
            f"{capacity} bytes ({capacity - used} free)",
        )
    if new_used < 0:
        raise conflict(
            "archive_accounting_mismatch",
            f"archive location {location['code']} records {used} used bytes but "
            f"{-delta} would be freed; run archive verify",
        )
    store.conn.execute(
        "UPDATE archive_locations SET used_bytes = ?, "
        "status = CASE WHEN ? = capacity_bytes THEN 'full' "
        "WHEN status = 'full' THEN 'active' ELSE status END, "
        "updated_at = ? WHERE code = ?",
        (new_used, new_used, rc.now_text(), location["code"]),
    )
    location["used_bytes"] = new_used
    return new_used


def insert_copy_row(
    store: Store, *, product: Row, location_code: str, copy_role: str, actor: str, stamp: str
) -> int:
    """Insert one copy-ledger row snapshotting the product's size/checksum."""
    return rc.insert_row(
        store,
        "product_copies",
        {
            "product_code": product["code"],
            "archive_location_code": location_code,
            "copy_role": copy_role,
            "size_bytes": int(product["size_bytes"]),
            "checksum_sha256": product["checksum_sha256"],
            "fixity_status": "unknown",
            "last_fixity_check_at": None,
            "created_by": actor,
            "created_at": stamp,
            "updated_at": stamp,
        },
    )


def archive_product(store: Store, *, actor: str, code: str, location_code: str) -> Row:
    """validated -> archived at a location, capacity checked in-transaction.

    Archiving also writes the product's primary copy row; the bytes
    charged here are that primary copy's, never charged twice.
    """
    actor, code = vt.require_actor_code(actor, code)
    location_code = vt.require_code(location_code, "location_code")
    with store.transaction():
        product = store.fetch("data_products", code, "product")
        rc.check_transition(str(product["status"]), "archived", PRODUCT_TRANSITIONS, "product")
        location = store.fetch("archive_locations", location_code, "archive_location")
        require_active_location(location, "products archive only to active locations")
        size = int(product["size_bytes"])
        require_capacity(location, size, f"archiving {code}")
        stamp = rc.now_text()
        rc.update_row(
            store,
            "data_products",
            code,
            status="archived",
            archive_location_code=location_code,
            archived_at=stamp,
            updated_at=stamp,
        )
        new_used = adjust_used_bytes(store, location, size)
        insert_copy_row(
            store,
            product=product,
            location_code=location_code,
            copy_role="primary",
            actor=actor,
            stamp=stamp,
        )
        store.audit_action(
            actor,
            "product.archive",
            code,
            location=location_code,
            size_bytes=size,
            used_bytes=new_used,
        )
        return store.fetch("data_products", code, "product")


def withdraw_product(store: Store, *, actor: str, code: str, reason: str = "") -> Row:
    """Withdraw a product, removing every copy and freeing its bytes.

    The primary copy frees the archive location and each replica or
    offsite copy frees its own location, all in the one transaction;
    the copy rows are deleted so no ledger entry outlives the product
    it preserved. The last archive location stays on the product row
    as history.
    """
    actor, code = vt.require_actor_code(actor, code)
    reason = vt.optional_text(reason, "reason")
    with store.transaction():
        product = store.fetch("data_products", code, "product")
        rc.check_transition(str(product["status"]), "withdrawn", PRODUCT_TRANSITIONS, "product")
        copies = store.query(
            "SELECT * FROM product_copies WHERE product_code = ? ORDER BY id", (code,)
        )
        freed = 0
        for copy in copies:
            location = store.fetch(
                "archive_locations", str(copy["archive_location_code"]), "archive_location"
            )
            adjust_used_bytes(store, location, -int(copy["size_bytes"]))
            freed += int(copy["size_bytes"])
        if not copies and product["status"] == "archived" and product["archive_location_code"]:
            # No copy ledger (a primary deleted by direct SQL): fall back
            # to the pre-ledger accounting so withdrawal still frees the
            # bytes archiving charged, rather than stranding them.
            location = store.fetch(
                "archive_locations",
                str(product["archive_location_code"]),
                "archive_location",
            )
            freed = int(product["size_bytes"])
            adjust_used_bytes(store, location, -freed)
        store.conn.execute("DELETE FROM product_copies WHERE product_code = ?", (code,))
        rc.update_row(store, "data_products", code, status="withdrawn")
        store.audit_action(
            actor,
            "product.withdraw",
            code,
            **{"from": product["status"]},
            freed_bytes=freed,
            copies_removed=len(copies),
            reason=reason,
        )
        return store.fetch("data_products", code, "product")
