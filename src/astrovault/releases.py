"""Data releases: curated product sets published as a citable whole.

Lifecycle: ``draft -> frozen -> published -> withdrawn`` (withdrawal is
also possible from draft/frozen). Items may be added or removed only
in draft, and only validated or archived products may join. Freezing
locks the item set and requires at least one item, so a frozen release
can always be published or withdrawn, never stranded empty.
Publishing re-reads every item inside the write transaction: if any
product's proprietary embargo has not passed by the publish date
(``proprietary_until >= published_on``, the same boundary
:func:`astrovault.products.product_access` uses), publication is refused
as a partial answer listing the embargoed items and nothing changes.

Publication stores the manifest SHA-256 (see ``release_manifest``);
the DOI is validated for shape only and is never registered with a
DOI agency.

Embargo boundary: a product whose ``proprietary_until`` is
2027-01-31 is still embargoed on 2027-01-31 and public on
2027-02-01, matching ``product_access``. Publishing therefore
refuses a publish date on or before any item's embargo date and
lists every offending item, not just the first, so one refusal
tells the operator the earliest date that would succeed — the day
after the latest ``proprietary_until`` in the list. Items added to
a draft are not embargo-checked at add time, because a release is
normally assembled before its products become public.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.declarations_funding_releases import (
    RELEASE_ITEM_PRODUCT_STATUSES,
    RELEASE_STATUSES,
    RELEASE_TRANSITIONS,
)
from astrovault.errors import conflict, missing, state
from astrovault.registry_shapes import inserter, lister
from astrovault.release_manifest import manifest_digest, release_item_rows
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    parse_date,
    utc_now,
)
from astrovault.validation_text import (
    optional_doi,
    optional_text,
    require_actor_code,
    require_actor_codes,
    require_code,
    require_text,
    require_version_label,
)

_insert = inserter("data_releases", "release")


def _enrich(store: Store, release: Row) -> Row:
    """Attach item count and total bytes with one aggregate query."""
    row = store.query_one(
        "SELECT COUNT(*) AS item_count, COALESCE(SUM(p.size_bytes), 0) AS total_bytes "
        "FROM release_items i JOIN data_products p ON p.code = i.product_code "
        "WHERE i.release_code = ?",
        (release["code"],),
    )
    release["item_count"] = int(row["item_count"]) if row else 0
    release["total_bytes"] = int(row["total_bytes"]) if row else 0
    return release


def create_release(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    version_label: str,
    description: str = "",
    doi: str | None = None,
    notes: str = "",
) -> Row:
    actor, code = require_actor_code(actor, code)
    values = rc.coded_values(
        code,
        status="draft",
        name=require_text(name, "name"),
        version_label=require_version_label(version_label),
        description=optional_text(description, "description"),
        doi=optional_doi(doi),
        notes=optional_text(notes, "notes"),
    )
    with store.transaction():
        row = _insert(
            store, values, actor, version_label=values["version_label"], doi=values["doi"]
        )
        return _enrich(store, row)


def get_release(store: Store, code: str) -> Row:
    return _enrich(store, store.fetch("data_releases", require_code(code), "release"))


list_releases = lister(
    "data_releases",
    RELEASE_STATUSES,
    ("code", "name", "version_label", "doi", "description", "notes"),
)


def list_release_items(
    store: Store, *, code: str, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    code = require_code(code)
    store.fetch("data_releases", code, "release")
    return rc.paged_rows(
        store,
        select=(
            "i.release_code, i.product_code, i.added_by, i.added_at, "
            "p.status AS product_status, p.product_type, p.file_path, "
            "p.size_bytes, p.checksum_sha256, p.proprietary_until"
        ),
        from_sql="FROM release_items i JOIN data_products p ON p.code = i.product_code",
        equals={"i.release_code": code},
        order_by="i.product_code",
        page=(limit, offset),
    )


def _require_draft(release: Row, verb: str) -> None:
    if release["status"] != "draft":
        raise state(
            "release_not_draft",
            f"release {release['code']} is {release['status']}; items can only be "
            f"{verb} while it is draft (freezing locks the item set)",
        )


def add_release_item(store: Store, *, actor: str, code: str, product_code: str) -> Row:
    actor, code, product_code = require_actor_codes(actor, code=code, product_code=product_code)
    with store.transaction():
        release = store.fetch("data_releases", code, "release")
        _require_draft(release, "added")
        product = store.fetch("data_products", product_code, "product")
        if product["status"] not in RELEASE_ITEM_PRODUCT_STATUSES:
            raise state(
                "release_item_not_ready",
                f"product {product_code} is {product['status']}; only validated or "
                "archived products may join a release",
            )
        existing = store.query_one(
            "SELECT product_code FROM release_items " "WHERE release_code = ? AND product_code = ?",
            (code, product_code),
        )
        if existing is not None:
            raise conflict(
                "release_item_exists",
                f"product {product_code} is already an item of release {code}",
            )
        rc.insert_row(
            store,
            "release_items",
            {
                "release_code": code,
                "product_code": product_code,
                "added_by": actor,
                "added_at": rc.now_text(),
            },
            stamp_created=False,
            stamp_updated=False,
        )
        store.audit_action(actor, "release.add_item", code, product=product_code)
        item = next(
            row for row in release_item_rows(store, code) if row["product_code"] == product_code
        )
        return item


def remove_release_item(store: Store, *, actor: str, code: str, product_code: str) -> Row:
    actor, code, product_code = require_actor_codes(actor, code=code, product_code=product_code)
    with store.transaction():
        release = store.fetch("data_releases", code, "release")
        _require_draft(release, "removed")
        cursor = store.conn.execute(
            "DELETE FROM release_items WHERE release_code = ? AND product_code = ?",
            (code, product_code),
        )
        if cursor.rowcount == 0:
            raise missing(
                "release_item_not_found",
                f"product {product_code} is not an item of release {code}",
            )
        store.audit_action(actor, "release.remove_item", code, product=product_code)
        remaining = _enrich(store, dict(release))["item_count"]
        return {
            "release_code": code,
            "product_code": product_code,
            "removed": True,
            "remaining_items": remaining,
        }


def freeze_release(store: Store, *, actor: str, code: str) -> Row:
    actor, code = require_actor_code(actor, code)
    with store.transaction():
        release = store.fetch("data_releases", code, "release")
        rc.check_transition(str(release["status"]), "frozen", RELEASE_TRANSITIONS, "release")
        if _enrich(store, dict(release))["item_count"] == 0:
            raise state(
                "release_empty",
                f"release {code} has no items; add at least one validated or "
                "archived product before freezing",
            )
        row = rc.apply_update(
            store,
            actor,
            code,
            {"status": "frozen", "frozen_at": rc.now_text(), "frozen_by": actor},
            "release.freeze",
            {"from": release["status"]},
            table="data_releases",
            label="release",
        )
        return _enrich(store, row)


def publish_release(
    store: Store, *, actor: str, code: str, published_on: str | None = None
) -> dict[str, object]:
    """Publish a frozen release, or refuse listing embargoed items.

    The embargo refusal is a partial answer (``published`` false, the
    embargoed items named, exit 1 at the CLI), not an exception: the
    operator needs the list, and the release stays frozen untouched.
    """
    actor, code = require_actor_code(actor, code)
    publish_date = parse_date(published_on, "published_on") if published_on else utc_now().date()
    with store.transaction():
        release = store.fetch("data_releases", code, "release")
        rc.check_transition(str(release["status"]), "published", RELEASE_TRANSITIONS, "release")
        items, digest = manifest_digest(store, release)
        embargoed = [
            {
                "product_code": item["product_code"],
                "proprietary_until": item["proprietary_until"],
            }
            for item in items
            if item["proprietary_until"] is not None
            and str(item["proprietary_until"]) >= publish_date.isoformat()
        ]
        if embargoed:
            return {
                "code": code,
                "status": release["status"],
                "published": False,
                "published_on": publish_date.isoformat(),
                "item_count": len(items),
                "embargoed_items": embargoed,
                "manifest_sha256": None,
            }
        row = rc.apply_update(
            store,
            actor,
            code,
            {
                "status": "published",
                "published_on": publish_date.isoformat(),
                "published_by": actor,
                "manifest_sha256": digest,
            },
            "release.publish",
            {"published_on": publish_date.isoformat(), "manifest_sha256": digest},
            table="data_releases",
            label="release",
        )
        return {
            "code": code,
            "status": row["status"],
            "published": True,
            "published_on": publish_date.isoformat(),
            "item_count": len(items),
            "embargoed_items": [],
            "manifest_sha256": digest,
            "release": _enrich(store, row),
        }


def withdraw_release(store: Store, *, actor: str, code: str, reason: str = "") -> Row:
    actor, code = require_actor_code(actor, code)
    reason = optional_text(reason, "reason")
    with store.transaction():
        release = store.fetch("data_releases", code, "release")
        rc.check_transition(str(release["status"]), "withdrawn", RELEASE_TRANSITIONS, "release")
        row = rc.apply_update(
            store,
            actor,
            code,
            {
                "status": "withdrawn",
                "withdrawn_by": actor,
                "withdrawn_at": rc.now_text(),
                "withdrawal_reason": reason,
            },
            "release.withdraw",
            {"from": release["status"], "reason": reason},
            table="data_releases",
            label="release",
        )
        return _enrich(store, row)
