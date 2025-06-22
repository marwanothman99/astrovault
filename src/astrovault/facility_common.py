"""Shared shapes for facility systems and their readings.

Power, cooling, and network readings all follow one pattern: validate
the parent system inside the write transaction, refuse readings for a
decommissioned system, refuse a second reading at the same instant
(two values for one moment cannot both be the record), insert, and
audit. That shape lives here once; each subsystem states its table,
parent, and values. Timestamps are minute-aligned UTC text, so stored
values compare exactly as text and as instants.

The reading tail itself — insert, audit under the subsystem's
action name, return the fresh row — is the shared
``registry_common.insert_audited_row`` shape that mirror
cleanings, image-quality readings, and throughput measurements
also use, so an audited child row means the same thing in every
subsystem. What stays here is the facility-specific judgement:
the parent must be live, and one reading per parent per instant
is a conflict naming the parent, not a silent overwrite.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from astrovault import registry_common as rc
from astrovault import validation_text as vt
from astrovault import vocab_facilities as vfac
from astrovault.errors import conflict, state
from astrovault.registry_shapes import (
    Enrich,
    FilterSpec,
    Getter,
    Lister,
    StatusSetter,
    child_lister,
    entity_shapes,
)
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    DateRange,
    format_datetime,
    parse_datetime,
    parse_range,
    require_minute_aligned,
)


def parse_at(value: str, field: str) -> str:
    """One minute-aligned UTC instant as stored text."""
    return format_datetime(require_minute_aligned(parse_datetime(value, field), field))


def optional_at(value: str | None, field: str = "at") -> str | None:
    """An optional report instant; None means unbounded/latest."""
    return parse_at(value, field) if value else None


def report_range(from_date: str | None, to_date: str | None) -> DateRange:
    """Inclusive report date range; reversed bounds are refused."""
    return parse_range(from_date, to_date)


def require_live_system(row: Row, label: str, action: str) -> None:
    """Refuse readings/events for a decommissioned facility system."""
    if row["status"] == "decommissioned":
        raise state(
            f"{label}_decommissioned",
            f"{label} {row['code']} is decommissioned; {action} is refused",
        )


@dataclass(frozen=True)
class ReadingSpec:
    """One subsystem's reading/check table shape, declared once."""

    table: str
    label: str
    parent_table: str
    parent_label: str
    parent_column: str
    at_column: str
    audit_action: str


def record_reading(
    store: Store,
    spec: ReadingSpec,
    *,
    actor: str,
    parent_code: str,
    at: str,
    values: Mapping[str, object],
) -> Row:
    """Insert one reading/check row for a live parent, audited.

    The parent is re-read inside the write transaction, so a system
    decommissioned concurrently cannot accept a reading, and the
    duplicate-instant check reads under the same write lock (the
    UNIQUE constraint is the backstop).
    """
    with store.transaction():
        parent = store.fetch(spec.parent_table, parent_code, spec.parent_label)
        require_live_system(parent, spec.parent_label, "recording a reading")
        duplicate = store.query_one(
            f"SELECT id FROM {spec.table} "  # noqa: S608
            f"WHERE {spec.parent_column} = ? AND {spec.at_column} = ?",
            (parent_code, at),
        )
        if duplicate is not None:
            raise conflict(
                f"{spec.label}_exists",
                f"{spec.parent_label} {parent_code} already has a {spec.label} at {at}",
            )
        return rc.insert_audited_row(
            store,
            spec.table,
            {spec.parent_column: parent_code, spec.at_column: at, **values},
            actor,
            spec.audit_action,
            **{spec.parent_column: parent_code, spec.at_column: at},
        )


def latest_child_sql(table: str, parent_column: str, at_column: str) -> str:
    """SQL fragment: each parent's newest child row at or before ``:at``.

    Bind ``at`` (NULL for the newest overall). The window ranks within
    each parent, so callers join once instead of querying per system.
    Table/column names are internal constants, never caller input.
    """
    return (
        f"SELECT *, ROW_NUMBER() OVER (PARTITION BY {parent_column} "  # noqa: S608
        f"ORDER BY {at_column} DESC, id DESC) AS rank FROM {table} "
        f"WHERE (:at IS NULL OR {at_column} <= :at)"
    )


def reading_recorder(spec: ReadingSpec) -> Callable[..., Row]:
    """Bind one subsystem's reading shape; callers state code/at/values."""

    def record(
        store: Store, *, actor: str, parent_code: str, at: str, values: Mapping[str, object]
    ) -> Row:
        return record_reading(
            store, spec, actor=actor, parent_code=parent_code, at=at, values=values
        )

    return record


def system_values(code: str, notes: str, **fields: object) -> dict[str, object]:
    """Creator values for a facility system in its initial status."""
    return rc.coded_values(
        code, status="operational", notes=vt.optional_text(notes, "notes"), **fields
    )


def insert_at_site(
    store: Store,
    insert: Callable[..., Row],
    values: Mapping[str, object],
    actor: str,
    site_code: str,
    **detail: object,
) -> Row:
    """Insert one site-scoped system, site verified in the transaction."""
    with store.transaction():
        store.fetch("sites", site_code, "site")
        return insert(store, values, actor, site=site_code, **detail)


def validate_system(
    actor: str, code: str, site_code: str, kind: str, kinds: tuple[str, ...]
) -> tuple[str, str, str, str]:
    """Actor/code/site/kind validation every site system creator shares."""
    actor, code = vt.require_actor_code(actor, code)
    return (
        actor,
        code,
        vt.require_code(site_code, "site_code"),
        vt.require_choice(kind, kinds, "kind"),
    )


def partial_report(
    ok: bool, rows: list[Row], limit: int, offset: int, **fields: object
) -> dict[str, object]:
    """Report payload shape: ok flag, headline fields, one page, total.

    Paging bounds are validated here so every facility report refuses
    the same unusable limit/offset instead of restating the check.
    """
    limit, offset = rc.page_bounds(limit, offset)
    return {"ok": ok, **fields, "records": rows[offset : offset + limit], "total": len(rows)}


def facility_shapes(
    table: str,
    label: str,
    search: tuple[str, ...],
    *,
    filters: tuple[FilterSpec, ...] = (),
    enrich: Enrich | None = None,
) -> tuple[Getter, Lister, StatusSetter]:
    """Getter/lister/status-setter with the shared facility lifecycle.

    Every facility system uses the same operational/maintenance/fault/
    decommissioned vocabulary and transitions; callers state only the
    table, label, searchable columns, filters, and any enrichment.
    """
    return entity_shapes(
        table,
        label,
        vfac.FACILITY_STATUSES,
        vfac.FACILITY_TRANSITIONS,
        search,
        enrich=enrich,
        filters=filters,
    )


def reading_lister(
    table: str,
    parent_column: str,
    parent_table: str,
    parent_label: str,
    *,
    at_column: str,
    enrich: Enrich | None = None,
) -> Lister:
    """Newest-first paged readings/checks for one parent system."""
    return child_lister(
        table,
        f"{at_column} DESC, id DESC",
        ((parent_column, None),),
        parent=(parent_column, parent_table, parent_label),
        enrich=enrich,
    )


def optional_parent(
    store: Store, code: str | None, field: str, table: str, label: str
) -> str | None:
    """Validate an optional report scope and require it to exist."""
    code = vt.optional_code(code, field)
    if code is not None:
        store.fetch(table, code, label)
    return code
