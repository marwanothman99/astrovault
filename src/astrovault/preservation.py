"""Preservation policies, product assignment, and compliance reporting.

A policy states the fixity-check interval, the media refresh age, and
how many copies (primary included) each assigned product must hold.
Products are assigned explicitly; compliance judges archived,
assigned products against their policy and reports unassigned
archived products separately rather than inventing a policy for
them. An offsite copy is required only when ``copies_required`` is
at least two. Media age is the archive location's age since
creation: a location holding copies is due for refresh when its age
reaches the policy's ``media_refresh_years`` (calendar years, day
clamped like :func:`astrovault.validation_dates.add_months`).
"""

from __future__ import annotations

from datetime import date

from astrovault import registry_common as rc
from astrovault.declarations_registry import (
    PRESERVATION_POLICY_STATUSES,
    PRESERVATION_POLICY_TRANSITIONS,
)
from astrovault.errors import conflict
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_dates import add_months, parse_as_of_date, parse_date
from astrovault.validation_numbers import require_int
from astrovault.validation_text import (
    optional_code,
    optional_text,
    require_actor,
    require_actor_code,
    require_code,
    require_text,
)

_insert = inserter("preservation_policies", "preservation_policy")


def create_policy(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    fixity_interval_days: int,
    media_refresh_years: int,
    copies_required: int,
    notes: str = "",
) -> Row:
    actor, code = require_actor_code(actor, code)
    name = require_text(name, "name")
    fixity_interval_days = require_int(
        fixity_interval_days, "fixity_interval_days", minimum=1, maximum=3650
    )
    media_refresh_years = require_int(
        media_refresh_years, "media_refresh_years", minimum=1, maximum=100
    )
    copies_required = require_int(copies_required, "copies_required", minimum=1, maximum=100)
    notes = optional_text(notes, "notes")
    return _insert(
        store,
        {
            "code": code,
            "name": name,
            "fixity_interval_days": fixity_interval_days,
            "media_refresh_years": media_refresh_years,
            "copies_required": copies_required,
            "status": "active",
            "notes": notes,
        },
        actor,
        copies_required=copies_required,
        fixity_interval_days=fixity_interval_days,
    )


get_policy, list_policies, set_policy_status = entity_shapes(
    "preservation_policies",
    "preservation_policy",
    PRESERVATION_POLICY_STATUSES,
    PRESERVATION_POLICY_TRANSITIONS,
    ("code", "name"),
)


def assign_policy(store: Store, *, actor: str, product_code: str, policy_code: str | None) -> Row:
    """Assign a product to a preservation policy (or unassign with None).

    Assignment may precede archiving so a product is judged from the
    moment it lands; a retired policy accepts no new assignments, and
    a withdrawn product holds no copies to preserve.
    """
    actor = require_actor(actor)
    product_code = require_code(product_code, "product_code")
    policy_code = optional_code(policy_code, "policy_code")
    with store.transaction():
        product = store.fetch("data_products", product_code, "product")
        if product["status"] == "withdrawn":
            raise conflict(
                "product_withdrawn",
                f"product {product_code} is withdrawn; it holds no copies to preserve",
            )
        if policy_code is not None:
            policy = store.fetch("preservation_policies", policy_code, "preservation_policy")
            if policy["status"] != "active":
                raise conflict(
                    "preservation_policy_not_active",
                    f"preservation policy {policy_code} is {policy['status']}; "
                    "products assign only to active policies",
                )
        rc.update_row(store, "data_products", product_code, preservation_policy_code=policy_code)
        store.audit_action(
            actor,
            "preservation.assign",
            product_code,
            **{"from": product["preservation_policy_code"]},
            to=policy_code,
        )
        return store.fetch("data_products", product_code, "product")


# Archived, policy-assigned products with their copy tallies: the one
# set-based shape compliance and the metrics counts both read.
_TALLY = (
    "SELECT p.code AS product_code, p.preservation_policy_code AS policy_code, "
    "pol.copies_required AS copies_required, "
    "COUNT(c.id) AS copies, "
    "COALESCE(SUM(CASE WHEN c.copy_role = 'offsite' THEN 1 ELSE 0 END), 0) "
    "AS offsite_copies "
    "FROM data_products p "
    "JOIN preservation_policies pol ON pol.code = p.preservation_policy_code "
    "LEFT JOIN product_copies c ON c.product_code = p.code "
    "WHERE p.status = 'archived' "
    "AND (:policy_code IS NULL OR p.preservation_policy_code = :policy_code) "
    "GROUP BY p.code, p.preservation_policy_code, pol.copies_required"
)
_UNDER = "copies < copies_required"
_NO_OFFSITE = "copies_required >= 2 AND offsite_copies = 0"


def compliance_report(
    store: Store,
    *,
    policy_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Replication compliance: under-replicated or offsite-less products.

    A partial answer while anything is non-compliant: the CLI exits 1
    and prints the full report. Unassigned archived products are
    counted and listed separately; they do not fail the report,
    because no policy was ever chosen for them.
    """
    policy_code = optional_code(policy_code, "policy_code")
    if policy_code is not None:
        store.fetch("preservation_policies", policy_code, "preservation_policy")
    limit, offset = rc.page_bounds(limit, offset)
    params = {"policy_code": policy_code}
    summary = store.query_one(
        f"SELECT COUNT(*) AS checked, "  # noqa: S608 - static fragments
        f"COALESCE(SUM(CASE WHEN {_UNDER} THEN 1 ELSE 0 END), 0) AS under_replicated, "
        f"COALESCE(SUM(CASE WHEN {_NO_OFFSITE} THEN 1 ELSE 0 END), 0) AS without_offsite, "
        f"COALESCE(SUM(CASE WHEN {_UNDER} OR {_NO_OFFSITE} THEN 1 ELSE 0 END), 0) "
        f"AS non_compliant FROM ({_TALLY})",
        params,
    )
    rows = store.query(
        f"SELECT * FROM ({_TALLY}) WHERE {_UNDER} OR {_NO_OFFSITE} "  # noqa: S608
        "ORDER BY product_code LIMIT :limit OFFSET :offset",
        {**params, "limit": limit, "offset": offset},
    )
    for row in rows:
        reasons = []
        if int(row["copies"]) < int(row["copies_required"]):
            reasons.append("under_replicated")
        if int(row["copies_required"]) >= 2 and int(row["offsite_copies"]) == 0:
            reasons.append("no_offsite_copy")
        row["reasons"] = reasons
    unassigned = store.query(
        "SELECT code AS product_code FROM data_products WHERE status = 'archived' "
        "AND preservation_policy_code IS NULL ORDER BY code LIMIT ? OFFSET ?",
        (limit, offset),
    )
    unassigned_total = store.query_one(
        "SELECT COUNT(*) AS n FROM data_products WHERE status = 'archived' "
        "AND preservation_policy_code IS NULL"
    )
    assert summary is not None and unassigned_total is not None  # noqa: S101
    non_compliant = int(summary["non_compliant"])
    return {
        "ok": non_compliant == 0,
        "policy_code": policy_code,
        "checked_products": int(summary["checked"]),
        "compliant_products": int(summary["checked"]) - non_compliant,
        "non_compliant_count": non_compliant,
        "under_replicated_count": int(summary["under_replicated"]),
        "without_offsite_count": int(summary["without_offsite"]),
        "non_compliant": rows,
        "unassigned_archived_count": int(unassigned_total["n"]),
        "unassigned_archived": [str(row["product_code"]) for row in unassigned],
    }


def refresh_due_report(
    store: Store,
    *,
    policy_code: str,
    as_of: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Archive locations whose media age reached the policy refresh age.

    Age runs from the location's creation date (its media install
    proxy) to ``as_of``; only live locations (active or full) are
    judged. ``ok`` is false while a due location still holds copies,
    so the CLI exits 1 until the media is migrated or emptied.
    """
    policy_code = require_code(policy_code, "policy_code")
    policy = store.fetch("preservation_policies", policy_code, "preservation_policy")
    moment: date = parse_as_of_date(as_of)
    limit, offset = rc.page_bounds(limit, offset)
    years = int(policy["media_refresh_years"])
    locations = store.query(
        "SELECT l.code AS location_code, l.medium, l.status, l.created_at, "
        "l.capacity_bytes, l.used_bytes, COUNT(c.id) AS copies, "
        "COALESCE(SUM(c.size_bytes), 0) AS copy_bytes "
        "FROM archive_locations l "
        "LEFT JOIN product_copies c ON c.archive_location_code = l.code "
        "WHERE l.status IN ('active', 'full') "
        "GROUP BY l.code, l.medium, l.status, l.created_at, "
        "l.capacity_bytes, l.used_bytes ORDER BY l.code"
    )
    due: list[Row] = []
    for row in locations:
        created = parse_date(str(row["created_at"])[:10], "created_at")
        due_on = add_months(created, years * 12)
        row["media_age_days"] = (moment - created).days
        row["refresh_due_on"] = due_on.isoformat()
        row["refresh_due"] = moment >= due_on
        if row["refresh_due"]:
            due.append(row)
    holding = [row for row in due if int(row["copies"]) > 0]
    return {
        "ok": not holding,
        "policy_code": policy_code,
        "as_of": moment.isoformat(),
        "media_refresh_years": years,
        "locations_checked": len(locations),
        "refresh_due_count": len(due),
        "refresh_due_holding_copies": len(holding),
        "refresh_due": due[offset : offset + limit],
    }


def preservation_counts(store: Store) -> dict[str, int]:
    """Headline preservation figures, shared by metrics and health.

    Fixity mismatches and missing copies, under-replicated and
    offsite-less assigned products, unassigned archived products,
    and open media migrations: the numbers an operator watches.
    """
    row = store.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM preservation_policies WHERE status = 'active') "
        "AS active_preservation_policies, "
        "(SELECT COUNT(*) FROM product_copies) AS product_copies, "
        "(SELECT COUNT(*) FROM product_copies WHERE fixity_status = 'ok') "
        "AS fixity_ok_copies, "
        "(SELECT COUNT(*) FROM product_copies WHERE fixity_status = 'mismatch') "
        "AS fixity_mismatch_copies, "
        "(SELECT COUNT(*) FROM product_copies WHERE fixity_status = 'missing') "
        "AS fixity_missing_copies, "
        "(SELECT COUNT(*) FROM product_copies WHERE fixity_status = 'unknown') "
        "AS fixity_unknown_copies, "
        "(SELECT COUNT(*) FROM data_products WHERE status = 'archived' "
        "AND preservation_policy_code IS NULL) AS unassigned_archived_products, "
        "(SELECT COUNT(*) FROM media_migrations "
        "WHERE status IN ('planned', 'running', 'failed')) AS open_media_migrations, "
        "(SELECT COUNT(*) FROM media_migrations WHERE status = 'failed') "
        "AS failed_media_migrations, "
        "(SELECT COUNT(*) FROM fixity_audits WHERE status = 'running') "
        "AS running_fixity_audits"
    )
    tally = store.query_one(
        f"SELECT COALESCE(SUM(CASE WHEN {_UNDER} THEN 1 ELSE 0 END), 0) "  # noqa: S608
        f"AS under_replicated, "
        f"COALESCE(SUM(CASE WHEN {_NO_OFFSITE} THEN 1 ELSE 0 END), 0) "
        f"AS without_offsite FROM ({_TALLY})",
        {"policy_code": None},
    )
    assert row is not None and tally is not None  # noqa: S101
    counts = {key: int(value) for key, value in row.items()}
    counts["under_replicated_products"] = int(tally["under_replicated"])
    counts["products_without_offsite"] = int(tally["without_offsite"])
    return counts
