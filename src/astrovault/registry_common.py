"""Shared helpers for code-keyed registry entities.

List queries are set-based with nullable bound filter parameters and a
separate grouped count, so listing never loads a whole table into Python
and never issues a query per row.

Id-keyed child rows — facility readings, mirror cleanings,
image-quality readings, throughput measurements — share the
insert-audit-return tail in ``insert_audited_row``: the audit
entity is the action's prefix and its id the new row's, so each
subsystem states only its table, values, and audit detail.

Spectroscopy registries reuse these helpers rather than
growing parallel list and fetch logic.  Lamps and solutions
are code-keyed entities with statuses, which is exactly the
shape this module exists for; their domain modules add the
rules that make them spectroscopy -- lifetime arithmetic,
activation swaps -- and leave paging, filtering, and audit
plumbing to the shared code.  When a spectroscopy list
behaves differently from every other list in the system,
that is a bug by definition, and sharing the helper is how
the definition stays true.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from astrovault import validation_text as vt
from astrovault.errors import conflict, missing, refuse, state
from astrovault.schema import CODE_TABLES
from astrovault.sql_literals import FETCH_BY_ID_SQL
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, utc_now
from astrovault.validation_numbers import require_int

# A guard re-reads related state inside the write transaction and raises a
# typed error to veto a status change (for example, live child records).
StatusGuard = Callable[[Store, Row, str], None]

MAX_PAGE_SIZE = 500


def now_text() -> str:
    return format_datetime(utc_now())


# Tables keyed by an integer id rather than a stable code.
_ID_TABLES = frozenset(
    {
        "calibration_frames",
        "exposures",
        "credit_transactions",
        "invoice_lines",
        "invoice_payments",
        "staff_certifications",
        "handover_items",
        "night_log_entries",
        "notifications",
        "member_conflicts",
        "review_assignments",
        "panel_recommendations",
        "data_rights_extensions",
        "telemetry_readings",
        "pointing_observations",
        "focus_records",
        "survey_visits",
        "grant_budget_lines",
        "classification_options",
        "classifications",
        "product_copies",
        "enclosure_events",
        "power_readings",
        "cooling_readings",
        "link_checks",
        "mirror_events",
        "mirror_cleanings",
        "image_quality_readings",
        "throughput_measurements",
        "citation_snapshots",
        "publication_authors",
        "ephemeris_versions",
        "transit_observations",
        "rv_observations",
        "lamp_usage_log",
        "lamp_lines",
        "wave_solution_matches",
        "spectral_features",
    }
)


def coded_values(code: str, status: str = "active", **fields: object) -> dict[str, object]:
    """Creator values for a code-keyed record in its initial status.

    Most entities start ``active``; those with another initial status
    (draft grants and agreements, pending milestones, …) pass
    ``status=`` among the fields.
    """
    return {"code": code, "status": status, **fields}


def fetch_by_id(store: Store, table: str, row_id: int, label: str) -> Row:
    """Fetch one id-keyed row from an allowlisted table or raise NotFound."""
    if table not in _ID_TABLES:
        raise refuse("unknown_table", f"cannot fetch from {table!r}")
    row = store.query_one(FETCH_BY_ID_SQL[table], (row_id,))
    if row is None:
        raise missing(f"{label}_not_found", f"{label} not found: {row_id}")
    return row


_COLUMN_RE = re.compile(r"^[a-z][a-z0-9_]*$")


_INSERT_TABLES = (
    CODE_TABLES
    | _ID_TABLES
    | {
        "allocations",
        "proposal_co_investigators",
        "reviews",
        "run_targets",
        "environmental_readings",
        "site_conditions",
        "asset_maintenance_config",
        "credit_accounts",
        "site_staffing_requirements",
        "job_dependencies",
        "suppressed_emails",
        "panel_members",
        "telemetry_readings",
        "pointing_observations",
        "focus_records",
        "release_items",
        "product_copies",
        "outage_affected_systems",
        "publication_proposals",
        "publication_products",
        "publication_releases",
        "publication_grants",
    }
)


def insert_row(
    store: Store,
    table: str,
    values: Mapping[str, object],
    *,
    stamp_created: bool = True,
    stamp_updated: bool = True,
) -> int:
    """Insert one row from a column mapping; returns the rowid.

    Table must be allowlisted and column names must be plain identifiers
    written by domain code (never user input); every value is bound.
    ``created_at``/``updated_at`` are stamped here unless supplied (or
    the table has no such column, as ``release_items``), so
    creators do not each restate the timestamp plumbing.
    """
    if table not in _INSERT_TABLES:
        raise refuse("unknown_table", f"cannot insert into {table!r}")
    row = dict(values)
    stamp = now_text()
    if stamp_created:
        row.setdefault("created_at", stamp)
    if stamp_updated:
        row.setdefault("updated_at", stamp)
    columns = list(row)
    for column in columns:
        if not _COLUMN_RE.match(column):
            raise refuse("unknown_column", f"cannot insert column {column!r}")
    placeholders = ", ".join("?" for _ in columns)
    cursor = store.conn.execute(
        # Table in _INSERT_TABLES, columns plain identifiers from
        # domain code (_COLUMN_RE); every value is bound.
        f"INSERT INTO {table}({', '.join(columns)}) VALUES ({placeholders})",  # noqa: S608 - _INSERT_TABLES/_COLUMN_RE allowlists
        tuple(row[column] for column in columns),
    )
    return int(cursor.lastrowid or 0)


def insert_audited_row(
    store: Store,
    table: str,
    values: Mapping[str, object],
    actor: str,
    action: str,
    detail: Mapping[str, object] | None = None,
    /,
    **extra: object,
) -> Row:
    """Insert one id-keyed child row, audit it, return it fresh.

    The shared tail behind facility readings, mirror cleanings,
    image-quality readings, and throughput measurements: the audit
    entity is the action's prefix and its id the new row's, so callers
    state only the table, values, and audit detail. Callers run their
    checks (and any sibling writes) inside their transaction first;
    nested calls join it.

    Audit detail keywords ride beside the row exactly as the caller
    states them, so the audit trail keeps the domain's own words
    (mirror, method, gain) rather than a generic column dump. The
    returned row is re-read after the insert, so defaults and
    stamps the database applied are what the caller reports.
    """
    row_id = insert_row(store, table, values)
    store.audit_action(actor, action, str(row_id), detail, **extra)
    row = store.query_one(FETCH_BY_ID_SQL[table], (row_id,))
    assert row is not None  # noqa: S101 - just inserted in this transaction
    return row


# Key column for update_row: code-keyed tables by code, id-keyed by id,
# credit accounts by their institution.
_UPDATE_KEYS = {table: "code" for table in CODE_TABLES} | {
    "allocations": "id",
    "calibration_frames": "id",
    "exposures": "id",
    "credit_accounts": "institution_code",
    "staff_certifications": "id",
    "handover_items": "id",
    "notifications": "id",
    "review_assignments": "id",
    "panel_recommendations": "id",
    "data_rights_extensions": "id",
    "telemetry_readings": "id",
    "pointing_observations": "id",
    "focus_records": "id",
    "survey_visits": "id",
    "grant_budget_lines": "id",
    "classification_options": "id",
    "classifications": "id",
    "product_copies": "id",
    "lamp_lines": "id",
    "spectral_features": "id",
}


def update_row(
    store: Store,
    table: str,
    key_value: object,
    values: Mapping[str, object] | None = None,
    /,
    **fields: object,
) -> None:
    """Update one row by its key, stamping ``updated_at``.

    The write-side twin of :func:`insert_row`: allowlisted table and plain
    identifier columns written by domain code, every value bound. Columns
    may be stated as keywords (the usual shape) or as one mapping built
    earlier; keywords win. Callers with conditional SQL (CASE/COALESCE)
    keep their hand-written UPDATE.
    """
    key_column = _UPDATE_KEYS.get(table)
    if key_column is None:
        raise refuse("unknown_table", f"cannot update {table!r}")
    row = {**(values or {}), **fields}
    row.setdefault("updated_at", now_text())
    for column in row:
        if not _COLUMN_RE.match(column):
            raise refuse("unknown_column", f"cannot update column {column!r}")
    assignments = ", ".join(f"{column} = ?" for column in row)
    store.conn.execute(
        # Table/key in _UPDATE_KEYS, columns plain identifiers from
        # domain code (_COLUMN_RE); every value is bound.
        f"UPDATE {table} SET {assignments} WHERE {key_column} = ?",  # noqa: S608 - _UPDATE_KEYS/_COLUMN_RE allowlists
        (*row.values(), key_value),
    )


def apply_update(
    store: Store,
    actor: str,
    code: str,
    values: Mapping[str, object],
    action: str,
    detail: Mapping[str, object],
    *,
    table: str,
    label: str,
) -> Row:
    """Update one code-keyed row, audit the change, return it fresh.

    The shared transition tail behind milestone, follow-up, job,
    expenditure, and in-kind lifecycle writes; callers run their
    checks inside their transaction first and enrich the result.
    """
    update_row(store, table, code, values)
    store.audit_action(actor, action, code, detail)
    return store.fetch(table, code, label)


def require_changes(changes: Mapping[str, object]) -> None:
    """Refuse an update that changes nothing, with the shared code."""
    if not changes:
        raise refuse("no_changes", "nothing to update")


def add_notes_change(changes: dict[str, object], notes: str | None) -> None:
    """Fold an optional notes correction into an update's changes."""
    if notes is not None:
        changes["notes"] = vt.optional_text(notes, "notes")


def insert_link_row(store: Store, table: str, actor: str, **pair: object) -> None:
    """Insert one many-to-many link row stamped with who added it.

    Link tables (release items, publication links) carry ``added_by``
    and ``added_at`` instead of the created/updated tail; stating the
    stamp shape once keeps every link writer identical.
    """
    insert_row(
        store,
        table,
        {**pair, "added_by": actor, "added_at": now_text()},
        stamp_created=False,
        stamp_updated=False,
    )


def ensure_absent(store: Store, table: str, code: str, label: str) -> None:
    if store.exists(table, code):
        raise conflict(f"{label}_exists", f"{label} already exists: {code}")


def check_transition(
    current: str, target: str, transitions: dict[str, tuple[str, ...]], label: str
) -> None:
    if target == current:
        raise state("already_in_state", f"{label} is already {current}")
    if target not in transitions.get(current, ()):
        raise state("invalid_transition", f"{label} cannot move from {current} to {target}")


# A transition check runs inside the write transaction after the
# lifecycle check; it may veto with a typed error and returns extra
# column values and audit detail merged into the write.
TransitionCheck = Callable[[Row, str], tuple[Mapping[str, object], Mapping[str, object]]]


def transition(
    store: Store,
    *,
    table: str,
    label: str,
    actor: str,
    code: str,
    target: str,
    transitions: dict[str, tuple[str, ...]],
    noun: str,
    values: Mapping[str, object] | None = None,
    action: str | None = None,
    detail: Mapping[str, object] | None = None,
    check: TransitionCheck | None = None,
) -> Row:
    """One lifecycle transition with its checks, atomically audited.

    The shared shape behind milestone submit/accept/return, in-kind
    receive/verify, expenditure reimbursement, and follow-up
    expire/complete: validate actor/code, re-read inside the write
    transaction, check the declared transition, run the caller's
    check (segregation, evidence, expiry, …), then update and audit
    through :func:`apply_update`. The audit action defaults to
    ``<label>.<target>``.
    """
    actor, code = vt.require_actor_code(actor, code)
    with store.transaction():
        row = store.fetch(table, code, label)
        check_transition(str(row["status"]), target, transitions, noun)
        extra_values, extra_detail = check(row, actor) if check is not None else ({}, {})
        return apply_update(
            store,
            actor,
            code,
            {"status": target, **(values or {}), **extra_values},
            action or f"{label}.{target}",
            {**(detail or {}), **extra_detail},
            table=table,
            label=label,
        )


def set_status(
    store: Store,
    *,
    actor: str,
    table: str,
    label: str,
    code: str,
    status: str,
    statuses: tuple[str, ...],
    transitions: dict[str, tuple[str, ...]],
    audit_action: str,
    guard: StatusGuard | None = None,
) -> Row:
    """Move one code-keyed record through its declared lifecycle.

    The single implementation behind every entity's status command: validate,
    re-read inside the write transaction, check the declared transition, run
    the optional cross-entity guard, update, and audit — atomically.
    """
    actor = vt.require_actor(actor)
    code = vt.require_code(code)
    status = vt.require_choice(status, statuses, "status")
    with store.transaction():
        row = store.fetch(table, code, label)
        check_transition(str(row["status"]), status, transitions, label)
        if guard is not None:
            guard(store, row, status)
        update_row(store, table, code, {"status": status})
        store.audit_action(actor, audit_action, code, **{"from": row["status"]}, to=status)
        return store.fetch(table, code, label)


def page_bounds(limit: int, offset: int) -> tuple[int, int]:
    return (
        require_int(limit, "limit", minimum=1, maximum=MAX_PAGE_SIZE),
        require_int(offset, "offset", minimum=0, maximum=10_000_000),
    )


def equals_clauses(equals: dict[str, object]) -> tuple[str, dict[str, object]]:
    """Optional equality filters as a WHERE fragment plus bound params.

    Keys are column names, optionally table-qualified (``a.status``);
    the parameter name is the bare column. A ``None`` value matches
    every row. Column names are internal constants, checked as plain
    identifiers so they can never carry user input into the SQL text.
    """
    clauses = []
    bound: dict[str, object] = {}
    for column, value in equals.items():
        if not re.fullmatch(r"([a-z][a-z0-9_]*\.)?[a-z][a-z0-9_]*", column):
            raise refuse("unknown_column", f"cannot filter by {column!r}")
        param = column.rsplit(".", 1)[-1]
        clauses.append(f"(:{param} IS NULL OR {column} = :{param})")
        bound[param] = value
    return " AND ".join(clauses), bound


def list_rows(
    store: Store,
    table: str,
    *,
    status: str | None,
    search: str | None,
    search_columns: tuple[str, ...],
    limit: int,
    offset: int,
    equality: tuple[str, object] | None = None,
    filters: tuple[tuple[str, object], ...] = (),
) -> tuple[list[Row], int]:
    """Return one page plus the total matching count for an allowlisted table.

    ``equality``/``filters`` are typed ``(column, value)`` pairs: columns
    must be on the static allowlist and values are always bound, never
    interpolated. A ``None`` value means "no filter", matching the nullable
    status/search parameters. No caller can inject a raw SQL fragment.
    """
    if table not in CODE_TABLES:
        raise refuse("unknown_table", f"cannot list {table!r}")
    for column in search_columns:
        if column not in _SEARCH_COLUMNS:
            raise refuse("unknown_column", f"cannot search {column!r}")
    pairs = ((equality,) if equality is not None else ()) + filters
    for column, _value in pairs:
        if column not in _EQUALITY_COLUMNS:
            raise refuse("unknown_column", f"cannot filter by {column!r}")
    limit, offset = page_bounds(limit, offset)
    pattern = f"%{vt.escape_like(search)}%" if search else None
    search_sql = " OR ".join(f"{column} LIKE :pattern ESCAPE '\\'" for column in search_columns)
    fragment, params = equals_clauses({"status": status, **dict(pairs)})
    where = f"WHERE {fragment} AND (:pattern IS NULL OR ({search_sql}))"
    params["pattern"] = pattern
    count = store.conn.execute(
        # Table in CODE_TABLES; filter/search columns in the
        # _EQUALITY_COLUMNS/_SEARCH_COLUMNS allowlists; values bound.
        f"SELECT COUNT(*) AS n FROM {table} {where}",  # noqa: S608 - CODE_TABLES/column allowlists
        params,
    ).fetchone()
    rows = [
        dict(row)
        for row in store.conn.execute(
            # Table in CODE_TABLES; filter/search columns in the
            # _EQUALITY_COLUMNS/_SEARCH_COLUMNS allowlists; values bound.
            f"SELECT * FROM {table} {where} ORDER BY code "  # noqa: S608 - CODE_TABLES/column allowlists
            "LIMIT :limit OFFSET :offset",
            {**params, "limit": limit, "offset": offset},
        ).fetchall()
    ]
    return rows, int(count["n"])


def paged_rows(
    store: Store,
    *,
    select: str,
    from_sql: str,
    where: str = "",
    params: dict[str, object] | None = None,
    equals: dict[str, object] | None = None,
    order_by: str,
    page: tuple[int, int],
) -> tuple[list[Row], int]:
    """One page plus total for a set-based list query.

    ``select``/``from_sql``/``where``/``order_by`` are static SQL fragments
    written by domain code (never user input); every value travels in the
    bound ``params``. ``equals`` declares optional equality filters (see
    :func:`equals_clauses`); ``where`` then carries only the extra
    clauses, joined with AND. This is the shared count-then-page shape
    behind the frame, exposure, and archive-search lists.
    """
    bound = dict(params or {})
    if equals:
        fragment, equals_params = equals_clauses(equals)
        bound = {**equals_params, **bound}
        where = "WHERE " + fragment + (f" AND {where}" if where else "")
    params = bound
    limit, offset = page_bounds(*page)
    count = store.conn.execute(f"SELECT COUNT(*) AS n {from_sql} {where}", params).fetchone()
    rows = [
        dict(row)
        for row in store.conn.execute(
            f"SELECT {select} {from_sql} {where} "
            f"ORDER BY {order_by} LIMIT :limit OFFSET :offset",
            {**params, "limit": limit, "offset": offset},
        ).fetchall()
    ]
    return rows, int(count["n"])


def paged_table(
    store: Store,
    table: str,
    *,
    where: str = "",
    params: dict[str, object] | None = None,
    equals: dict[str, object] | None = None,
    order_by: str,
    page: tuple[int, int] = (100, 0),
) -> tuple[list[Row], int]:
    """One page of whole rows from an allowlisted table (``SELECT *``).

    The common case of :func:`paged_rows` for single-table lists; joins and
    computed columns keep the general form. ``equals`` declares optional
    equality filters by column name: a ``None`` value matches every row,
    anything else must equal the column, always as a bound parameter.
    Column names are internal constants, checked as plain identifiers.
    """
    if table not in _INSERT_TABLES and table not in {"audit_log", "environmental_readings"}:
        raise refuse("unknown_table", f"cannot list {table!r}")
    return paged_rows(
        store,
        select="*",
        from_sql=f"FROM {table}",
        where=where,
        params=params,
        equals=equals,
        order_by=order_by,
        page=page,
    )


# Child table -> (parent table, parent label, parent column) for
# list_child_rows; the parent must exist before its children are listed.
_CHILD_PARENTS = {
    "reviews": ("proposals", "proposal", "proposal_code"),
    "invoice_lines": ("invoices", "invoice", "invoice_code"),
    "invoice_payments": ("invoices", "invoice", "invoice_code"),
    "handover_items": ("handovers", "handover", "handover_code"),
    "panel_members": ("tac_panels", "panel", "panel_code"),
}


def list_child_rows(
    store: Store, table: str, parent_code: str, *, page: tuple[int, int] = (100, 0)
) -> tuple[list[Row], int]:
    """One page of rows belonging to a parent record, parent verified first.

    The shared shape behind reviews of a proposal and lines/payments of an
    invoice: the parent must exist (typed NotFound), then one set-based
    page ordered by the child's own id sequence.
    """
    parent = _CHILD_PARENTS.get(table)
    if parent is None:
        raise refuse("unknown_table", f"cannot list children from {table!r}")
    parent_table, parent_label, parent_column = parent
    parent_code = vt.require_code(parent_code, parent_column)
    store.fetch(parent_table, parent_code, parent_label)
    return paged_rows(
        store,
        select="*",
        from_sql=f"FROM {table}",
        where=f"WHERE {parent_column} = :parent",
        params={"parent": parent_code},
        order_by="id",
        page=page,
    )


@dataclass(frozen=True)
class Page:
    """One list request: status/search filters plus validated paging."""

    status: str | None = None
    search: str | None = None
    limit: int = 100
    offset: int = 0


def list_entities(
    store: Store,
    table: str,
    *,
    statuses: tuple[str, ...],
    search_columns: tuple[str, ...],
    page: Page | None = None,
    equality: tuple[str, object] | None = None,
    filters: tuple[tuple[str, object], ...] = (),
) -> tuple[list[Row], int]:
    """Validate the status filter, then list: the shared list-endpoint shape."""
    page = page or Page()
    status = page.status
    if status is not None:
        status = vt.require_choice(status, statuses, "status")
    return list_rows(
        store,
        table,
        status=status,
        search=page.search,
        search_columns=search_columns,
        limit=page.limit,
        offset=page.offset,
        equality=equality,
        filters=filters,
    )


_SEARCH_COLUMNS = frozenset(
    {
        "code",
        "name",
        "full_name",
        "email",
        "country",
        "detector",
        "title",
        "catalogue",
        "pipeline_name",
        "file_path",
        "description",
        "reason",
        "scope_code",
        "visitor_name",
        "visitor_email",
        "summary",
        "notes",
        "grating",
        "subject",
        "recipient_email",
        "dedupe_key",
        "unit",
        "resolution",
        "payee",
        "contact_email",
        "credit_terms",
        "evidence_reference",
        "version_label",
        "doi",
        "question",
        "source_description",
        "image_reference",
        "classifier_id",
        "option_code",
        "kind",
        "provider",
        "cause",
        "journal",
        "arxiv_id",
        "species",
        "element",
    }
)
_EQUALITY_COLUMNS = frozenset(
    {
        "site_code",
        "telescope_code",
        "institution_code",
        "cycle_code",
        "pi_code",
        "object_type",
        "instrument_code",
        "kind",
        "product_type",
        "run_code",
        "medium",
        "scope_type",
        "scope_code",
        "severity",
        "interlock_type",
        "assigned_to",
        "program_code",
        "guide_code",
        "role",
        "staff_role",
        "home_site_code",
        "staff_code",
        "shift_kind",
        "shift_code",
        "requested_by",
        "replacement_staff_code",
        "outgoing_staff_code",
        "incoming_staff_code",
        "assigned_staff_code",
        "priority",
        "claimed_by",
        "pipeline_name",
        "panel_code",
        "proposal_code",
        "reviewer_code",
        "science_category",
        "chair_code",
        "product_code",
        "investigator_code",
        "channel_code",
        "unit",
        "quality",
        "breach_level",
        "model_code",
        "filter_name",
        "target_code",
        "field_code",
        "event_code",
        "source",
        "classification",
        "config_code",
        "source_code",
        "grant_code",
        "category",
        "agreement_code",
        "project_code",
        "release_code",
        "subject_code",
        "classifier_id",
        "answer_option",
        "archive_location_code",
        "copy_role",
        "fixity_status",
        "policy_code",
        "cause",
        "from_location_code",
        "to_location_code",
        "is_gold",
        "coating",
        "substrate",
        "mirror_code",
        "operator_staff_code",
        "method",
        "publication_code",
        "year",
        "corresponding",
        "author_order",
        "discovery_method",
        "candidate_code",
        "observer_code",
        "lamp_type",
        "lamp_code",
        "solution_code",
    }
)
