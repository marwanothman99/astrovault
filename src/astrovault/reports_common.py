"""Shared reporting machinery: date ranges, exact rates, paged sections.

Every report is read-only and set-based: aggregates are computed in SQL
with bound parameters, never by loading a table into Python. The shared
conventions live here so all six reports agree:

- ``--from``/``--to`` are inclusive UTC dates. A timestamp column is in
  range when ``fromT00:00:00Z <= value < (to + 1 day)T00:00:00Z``; a date
  column when ``from <= value <= to``. Either bound may be omitted.
- Rates are basis points (10000 = 100%) in exact integer arithmetic,
  round-half-even via :func:`astrovault.validation_numbers.round_half_even_div` —
  the same rounding rule as money. A zero denominator yields 0 bps,
  never an error, so an empty database reports zeros.
- Sections are paged listings of aggregate rows: ``records`` plus the
  full ``total`` (and the ``limit``/``offset`` used), so nothing is
  silently truncated. Totals blocks are unpaged whole-report aggregates.
- Unknown filter codes are typed not-found errors (exit 1); a reversed
  date range is a validation error (exit 2).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from astrovault import registry_common as rc
from astrovault.store import Row, Store
from astrovault.validation_dates import DateRange, parse_date, parse_range, utc_now
from astrovault.validation_numbers import round_half_even_div
from astrovault.validation_text import optional_code

__all__ = [
    "ReportWindow",
    "as_of_date",
    "basis_points",
    "date_in_range",
    "envelope",
    "int_fields",
    "known_code",
    "mean_tenths",
    "merge_totals",
    "optional_equals",
    "page_records",
    "paged_section",
    "section",
    "ts_in_range",
]


@dataclass(frozen=True)
class ReportWindow:
    """The shared report window: inclusive dates plus section paging."""

    from_date: str | None = None
    to_date: str | None = None
    limit: int = 100
    offset: int = 0

    def span(self) -> DateRange:
        return parse_range(self.from_date, self.to_date)


def ts_in_range(column: str, prefix: str = "") -> str:
    """Nullable-bound predicate for a timestamp column (static column only)."""
    return (
        f"(:{prefix}from_ts IS NULL OR {column} >= :{prefix}from_ts) "
        f"AND (:{prefix}to_ts IS NULL OR {column} < :{prefix}to_ts)"
    )


def optional_equals(column: str, param: str) -> str:
    """Nullable equality predicate for one column (static names only).

    A ``None`` bound parameter matches every row; the shared spelling
    of the optional-filter clause reports otherwise restate per query.
    """
    return f"(:{param} IS NULL OR {column} = :{param})"


def date_in_range(column: str, prefix: str = "") -> str:
    """Nullable-bound predicate for a date column (static column only)."""
    return (
        f"(:{prefix}from_date IS NULL OR {column} >= :{prefix}from_date) "
        f"AND (:{prefix}to_date IS NULL OR {column} <= :{prefix}to_date)"
    )


def basis_points(numerator: int, denominator: int) -> int:
    """``numerator / denominator`` in basis points, round-half-even.

    Exact integer arithmetic; a zero denominator is 0 bps (an empty or
    not-yet-started population has no rate, and reports answer zeros
    rather than failing). Values above 10000 are legitimate where the
    numerator can exceed the denominator (oversubscription).
    """
    if denominator == 0:
        return 0
    return round_half_even_div(numerator * 10_000, denominator)


def mean_tenths(total: int, count: int) -> int | None:
    """Mean of integer scores in exact tenths, round-half-even; None if none."""
    if count == 0:
        return None
    return round_half_even_div(total * 10, count)


def known_code(store: Store, table: str, label: str, value: str | None, field: str) -> str | None:
    """Validate an optional filter code against its registry table."""
    code = optional_code(value, field)
    if code is not None:
        store.fetch(table, code, label)
    return code


def int_fields(row: Row | None, keys: tuple[str, ...]) -> dict[str, int]:
    """Integer fields of an aggregate row, NULL/absence read as zero."""
    return {key: int(row[key]) if row and row.get(key) is not None else 0 for key in keys}


def section(records: list[dict[str, Any]], total: int, limit: int, offset: int) -> Row:
    return {"records": records, "total": total, "limit": limit, "offset": offset}


def paged_section(
    store: Store, sql: str, params: dict[str, object], *, order_by: str, page: tuple[int, int]
) -> tuple[list[Row], int]:
    """One page of a grouped aggregate query plus its full group count.

    ``sql``/``order_by`` are static fragments written by report code;
    every value travels in the bound ``params``.
    """
    limit, offset = rc.page_bounds(*page)
    # sql is a static literal written by report code (paged_section
    # contract); every value travels in bound params.
    count = store.query_one(
        f"SELECT COUNT(*) AS n FROM ({sql})",  # noqa: S608 - static report SQL contract
        params,
    )
    rows = store.query(
        f"{sql} ORDER BY {order_by} LIMIT :page_limit OFFSET :page_offset",
        {**params, "page_limit": limit, "page_offset": offset},
    )
    return rows, int(count["n"]) if count else 0


def page_records(records: list[dict[str, Any]], limit: int, offset: int) -> Row:
    """Page already-grouped aggregate records from a multi-dimension query.

    Some reports compute totals and several grouped sections in one
    literal dimension-union statement; the grouped rows (never raw
    table rows) are sorted by the caller and paged here, with the
    same bounds validation as :func:`paged_section`.
    """
    limit, offset = rc.page_bounds(limit, offset)
    return section(records[offset : offset + limit], len(records), limit, offset)


def envelope(
    report: str, filters: dict[str, object], totals: dict[str, Any], sections: dict[str, Row]
) -> dict[str, object]:
    """The one report payload shape: name, filters, totals, sections."""
    return {"report": report, "filters": filters, "totals": totals, **sections}


def as_of_date(as_of: str | None) -> str:
    """An as-of judgement date, defaulting to today (UTC)."""
    return parse_date(as_of, "as_of").isoformat() if as_of else utc_now().date().isoformat()


def merge_totals(*sources: Row | None) -> dict[str, int]:
    """Merge aggregate rows into one totals dict, skipping absent rows."""
    totals: dict[str, int] = {}
    for source in sources:
        if source:
            totals.update({key: int(value) for key, value in source.items() if value is not None})
    return totals
