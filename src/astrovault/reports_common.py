"""Shared reporting machinery: date ranges, exact rates, paged sections.

Every report is read-only and set-based: aggregates are computed in SQL
with bound parameters, never by loading a table into Python. The shared
conventions live here so all six reports agree:

- ``--from``/``--to`` are inclusive UTC dates. A timestamp column is in
  range when ``fromT00:00:00Z <= value < (to + 1 day)T00:00:00Z``; a date
  column when ``from <= value <= to``. Either bound may be omitted.
- Rates are basis points (10000 = 100%) in exact integer arithmetic,
  round-half-even via :func:`astrovault.validation.round_half_even_div` —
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
from datetime import date, timedelta
from typing import Any

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.errors import ValidationError
from astrovault.store import Row, Store


@dataclass(frozen=True)
class DateRange:
    """An inclusive UTC date range with SQL-ready bound spellings."""

    from_date: date | None
    to_date: date | None

    @property
    def from_ts(self) -> str | None:
        return f"{self.from_date.isoformat()}T00:00:00Z" if self.from_date else None

    @property
    def to_ts_exclusive(self) -> str | None:
        if self.to_date is None:
            return None
        return f"{(self.to_date + timedelta(days=1)).isoformat()}T00:00:00Z"

    def filters(self) -> dict[str, object]:
        return {
            "from_date": self.from_date.isoformat() if self.from_date else None,
            "to_date": self.to_date.isoformat() if self.to_date else None,
        }

    def params(self, prefix: str = "") -> dict[str, object]:
        return {
            f"{prefix}from_ts": self.from_ts,
            f"{prefix}to_ts": self.to_ts_exclusive,
            f"{prefix}from_date": self.from_date.isoformat() if self.from_date else None,
            f"{prefix}to_date": self.to_date.isoformat() if self.to_date else None,
        }


def parse_range(from_date: str | None, to_date: str | None) -> DateRange:
    """Validate an optional inclusive range; reversed bounds are refused."""
    start = v.parse_date(from_date, "from_date") if from_date else None
    end = v.parse_date(to_date, "to_date") if to_date else None
    if start is not None and end is not None and end < start:
        raise ValidationError(
            f"to_date {end.isoformat()} is before from_date {start.isoformat()}",
            code="invalid_date_range",
        )
    return DateRange(start, end)


def ts_in_range(column: str, prefix: str = "") -> str:
    """Nullable-bound predicate for a timestamp column (static column only)."""
    return (
        f"(:{prefix}from_ts IS NULL OR {column} >= :{prefix}from_ts) "
        f"AND (:{prefix}to_ts IS NULL OR {column} < :{prefix}to_ts)"
    )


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
    return v.round_half_even_div(numerator * 10_000, denominator)


def mean_tenths(total: int, count: int) -> int | None:
    """Mean of integer scores in exact tenths, round-half-even; None if none."""
    if count == 0:
        return None
    return v.round_half_even_div(total * 10, count)


def known_code(store: Store, table: str, label: str, value: str | None, field: str) -> str | None:
    """Validate an optional filter code against its registry table."""
    code = v.optional_code(value, field)
    if code is not None:
        store.fetch(table, code, label)
    return code


def int_fields(row: Row | None, keys: tuple[str, ...]) -> dict[str, int]:
    """Integer fields of an aggregate row, NULL/absence read as zero."""
    return {key: int(row[key]) if row and row.get(key) is not None else 0 for key in keys}


def section(records: list[dict[str, Any]], total: int, limit: int, offset: int) -> Row:
    return {"records": records, "total": total, "limit": limit, "offset": offset}


def paged_section(
    store: Store,
    sql: str,
    params: dict[str, object],
    *,
    order_by: str,
    limit: int,
    offset: int,
) -> tuple[list[Row], int]:
    """One page of a grouped aggregate query plus its full group count.

    ``sql``/``order_by`` are static fragments written by report code;
    every value travels in the bound ``params``.
    """
    limit, offset = rc.page_bounds(limit, offset)
    count = store.query_one(f"SELECT COUNT(*) AS n FROM ({sql})", params)  # noqa: S608
    rows = store.query(
        f"{sql} ORDER BY {order_by} LIMIT :page_limit OFFSET :page_offset",
        {**params, "page_limit": limit, "page_offset": offset},
    )
    return rows, int(count["n"]) if count else 0


def envelope(
    report: str,
    filters: dict[str, object],
    totals: dict[str, Any],
    sections: dict[str, Row],
) -> dict[str, object]:
    """The one report payload shape: name, filters, totals, sections."""
    return {"report": report, "filters": filters, "totals": totals, **sections}
