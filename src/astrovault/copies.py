"""The product copy ledger: replica and offsite copies of archived data.

Every archived product holds exactly one ``primary`` copy, written by
archiving itself (or backfilled by migration 16) at its archive
location; those bytes are the ones archiving charged. Registering a
``replica`` or ``offsite`` copy charges its location the product's
size again, inside the write transaction, refusing when the location
is not active or the copy would exceed its capacity — copies beyond
the primary consume real capacity, they are not free metadata.
Removing a non-primary copy frees its bytes. The primary copy cannot
be removed directly: withdraw the product (removing every copy) or
migrate the primary to another location. Each copy snapshots the
product's size and checksum at registration, which is what fixity
audits verify against.
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault.archive import (
    adjust_used_bytes,
    insert_copy_row,
    require_active_location,
    require_capacity,
)
from astrovault.errors import conflict, missing
from astrovault.registry_list import paged_table
from astrovault.registry_write import now_text
from astrovault.store import Row, Store
from astrovault.vocab_registry import COPY_ROLES, FIXITY_STATUSES


def _fetch_copy(store: Store, product_code: str, location_code: str) -> Row:
    row = store.query_one(
        "SELECT * FROM product_copies WHERE product_code = ? AND archive_location_code = ?",
        (product_code, location_code),
    )
    if row is None:
        raise missing("copy_not_found", f"no copy of {product_code} at {location_code}")
    return row


def _copy_keys(product_code: str, location_code: str) -> tuple[str, str]:
    product, location = vt.require_codes(product_code=product_code, location_code=location_code)
    return product, location


def get_copy(store: Store, *, product_code: str, location_code: str) -> Row:
    return _fetch_copy(store, *_copy_keys(product_code, location_code))


def list_copies(
    store: Store,
    *,
    product_code: str | None = None,
    location_code: str | None = None,
    copy_role: str | None = None,
    fixity_status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    product_code, location_code = (
        vt.optional_code(product_code, "product_code"),
        vt.optional_code(location_code, "location_code"),
    )
    copy_role = vt.optional_choice(copy_role, COPY_ROLES, "copy_role")
    fixity_status = vt.optional_choice(fixity_status, FIXITY_STATUSES, "fixity_status")
    return paged_table(
        store,
        "product_copies",
        equals={
            "product_code": product_code,
            "archive_location_code": location_code,
            "copy_role": copy_role,
            "fixity_status": fixity_status,
        },
        order_by="product_code, archive_location_code",
        page=(limit, offset),
    )


def register_copy(
    store: Store,
    *,
    actor: str,
    product_code: str,
    location_code: str,
    copy_role: str,
    notes: str = "",
) -> Row:
    """Register a copy of an archived product at another location.

    A primary copy may only be (re)registered at the product's own
    archive location when none exists — the recovery path if the
    ledger row was lost — and charges nothing, because archiving
    already charged those bytes. Replica/offsite copies charge their
    location in full.
    """
    actor = vt.require_actor(actor)
    product_code, location_code = _copy_keys(product_code, location_code)
    copy_role = vt.require_choice(copy_role, COPY_ROLES, "copy_role")
    notes = vt.optional_text(notes, "notes")
    with store.transaction():
        product = store.fetch("data_products", product_code, "product")
        if product["status"] != "archived":
            raise conflict(
                "product_not_archived",
                f"product {product_code} is {product['status']}; only archived "
                "products hold copies",
            )
        location = store.fetch("archive_locations", location_code, "archive_location")
        existing = store.query_one(
            "SELECT id, copy_role FROM product_copies WHERE product_code = ? "
            "AND archive_location_code = ?",
            (product_code, location_code),
        )
        if existing is not None:
            raise conflict(
                "copy_exists",
                f"product {product_code} already has a {existing['copy_role']} "
                f"copy at {location_code}",
            )
        size = int(product["size_bytes"])
        charged = 0
        if copy_role == "primary":
            primary = store.query_one(
                "SELECT archive_location_code FROM product_copies "
                "WHERE product_code = ? AND copy_role = 'primary'",
                (product_code,),
            )
            if primary is not None:
                raise conflict(
                    "copy_primary_exists",
                    f"product {product_code} already has a primary copy at "
                    f"{primary['archive_location_code']}; migrate it instead",
                )
            if location_code != product["archive_location_code"]:
                raise conflict(
                    "copy_primary_location",
                    f"the primary copy of {product_code} belongs at its archive "
                    f"location {product['archive_location_code']}, not {location_code}",
                )
        else:
            require_active_location(location, "copies register only to active locations")
            require_capacity(location, size, f"copying {product_code}")
            adjust_used_bytes(store, location, size)
            charged = size
        stamp = now_text()
        copy_id = insert_copy_row(
            store,
            product=product,
            location_code=location_code,
            copy_role=copy_role,
            actor=actor,
            stamp=stamp,
        )
        if notes:
            store.conn.execute("UPDATE product_copies SET notes = ? WHERE id = ?", (notes, copy_id))
        store.audit_action(
            actor,
            "copy.register",
            product_code,
            location=location_code,
            role=copy_role,
            size_bytes=size,
            charged_bytes=charged,
        )
        return _fetch_copy(store, product_code, location_code)


def remove_copy(
    store: Store, *, actor: str, product_code: str, location_code: str, reason: str = ""
) -> Row:
    """Remove a replica/offsite copy, freeing its location's bytes."""
    actor = vt.require_actor(actor)
    product_code, location_code = _copy_keys(product_code, location_code)
    reason = vt.optional_text(reason, "reason")
    with store.transaction():
        copy = _fetch_copy(store, product_code, location_code)
        if copy["copy_role"] == "primary":
            raise conflict(
                "copy_primary_removal",
                f"the primary copy of {product_code} cannot be removed; "
                "withdraw the product or migrate the copy instead",
            )
        location = store.fetch("archive_locations", location_code, "archive_location")
        freed = int(copy["size_bytes"])
        adjust_used_bytes(store, location, -freed)
        store.conn.execute("DELETE FROM product_copies WHERE id = ?", (copy["id"],))
        store.audit_action(
            actor,
            "copy.remove",
            product_code,
            location=location_code,
            role=copy["copy_role"],
            freed_bytes=freed,
            reason=reason,
        )
        return {**copy, "freed_bytes": freed}
