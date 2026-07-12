"""The night log: append-only entries per site and date.

Entries are immutable by construction and by enforcement: this module
exposes no update or delete, the CLI registers none, and database
triggers (migration 9) refuse UPDATE/DELETE on the table outright. A
mistake is corrected by a new entry referencing the original
(``corrects_entry_id``), so the log always shows what was believed at
the time and what replaced it.
"""

from __future__ import annotations

from collections.abc import Mapping

from astrovault import staff as staff_domain
from astrovault.errors import conflict, missing
from astrovault.registry_shapes import query_lister
from astrovault.registry_write import fetch_by_id, insert_row
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date, parse_range, utc_now
from astrovault.validation_numbers import optional_id, require_id
from astrovault.validation_text import require_actor_codes, require_choice, require_text
from astrovault.vocab_coordination import NIGHT_LOG_CATEGORIES

_COLUMNS = (
    "e.*, (SELECT GROUP_CONCAT(c.id) FROM night_log_entries c "
    "WHERE c.corrects_entry_id = e.id) AS corrected_by_entry_ids"
)
_SELECT = (
    "SELECT e.*, (SELECT GROUP_CONCAT(c.id) FROM night_log_entries c "
    "WHERE c.corrects_entry_id = e.id) AS corrected_by_entry_ids "
    "FROM night_log_entries e"
)


def _enrich(row: Row) -> Row:
    corrected_by = row.get("corrected_by_entry_ids")
    row["corrected_by_entry_ids"] = (
        [int(part) for part in str(corrected_by).split(",")] if corrected_by else []
    )
    row["is_correction"] = row["corrects_entry_id"] is not None
    return row


def add_entry(
    store: Store,
    *,
    actor: str,
    site_code: str,
    author_staff_code: str,
    category: str,
    text: str,
    log_date: str | None = None,
    corrects_entry_id: int | None = None,
) -> Row:
    actor, site_code, author_staff_code = require_actor_codes(
        actor,
        site_code=site_code,
        author_staff_code=author_staff_code,
    )
    corrects = optional_id(corrects_entry_id, "corrects_entry_id")
    values: dict[str, object] = {
        "site_code": site_code,
        "log_date": (
            parse_date(log_date, "log_date").isoformat()
            if log_date
            else utc_now().date().isoformat()
        ),
        "author_staff_code": author_staff_code,
        "category": require_choice(category, NIGHT_LOG_CATEGORIES, "category"),
        "text": require_text(text, "text", max_length=4000),
        "corrects_entry_id": corrects,
    }
    with store.transaction():
        store.fetch("sites", site_code, "site")
        staff_domain.require_active_staff(store, author_staff_code)
        if corrects is not None:
            original = fetch_by_id(store, "night_log_entries", corrects, "night_log_entry")
            if original["site_code"] != site_code:
                raise conflict(
                    "night_log_correction_site_mismatch",
                    f"entry {original['id']} belongs to site {original['site_code']}; "
                    f"a correction at {site_code} cannot reference it",
                )
        entry_id = insert_row(store, "night_log_entries", values, stamp_updated=False)
        store.audit_action(
            actor,
            "night_log_entry.create",
            str(entry_id),
            site=site_code,
            author=author_staff_code,
            category=values["category"],
            corrects=values["corrects_entry_id"],
        )
        return get_entry(store, entry_id)


def get_entry(store: Store, entry_id: int) -> Row:
    entry_id = require_id(entry_id, "entry_id")
    row = store.query_one(f"{_SELECT} WHERE e.id = ?", (entry_id,))
    if row is None:
        raise missing("night_log_entry_not_found", f"night_log_entry not found: {entry_id}")
    return _enrich(row)


def _search_extra(
    given: Mapping[str, object],
) -> tuple[str, dict[str, object], frozenset[str], dict[str, object]]:
    return (
        "(:from_date IS NULL OR e.log_date >= :from_date) "
        "AND (:to_date IS NULL OR e.log_date <= :to_date) "
        "AND (:text_query IS NULL OR e.text LIKE :text_query ESCAPE '\\') ",
        _search_params(
            given.get("from_date"),  # type: ignore[arg-type]
            given.get("to_date"),  # type: ignore[arg-type]
            given.get("text_query"),  # type: ignore[arg-type]
        ),
        frozenset({"from_date", "to_date", "text_query"}),
        {},
    )


list_entries = query_lister(
    _COLUMNS,
    "FROM night_log_entries e",
    "e.log_date, e.id",
    {
        "site_code": ("e.site_code", None),
        "log_date": ("e.log_date", "date"),
        "author_staff_code": ("e.author_staff_code", None),
        "category": ("e.category", NIGHT_LOG_CATEGORIES),
    },
    enrich=_enrich,
    extra=_search_extra,
)


def _search_params(
    from_date: str | None, to_date: str | None, text_query: str | None
) -> dict[str, object]:
    """Bound parameters for the date-range and substring search filters.

    The substring is escaped for LIKE so a literal ``%`` or ``_`` in an
    operator's query matches itself, never a wildcard.
    """
    span = parse_range(from_date, to_date)
    pattern = None
    if text_query is not None:
        needle = require_text(text_query, "text_query", max_length=200)
        escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
    return {
        "from_date": span.from_date.isoformat() if span.from_date else None,
        "to_date": span.to_date.isoformat() if span.to_date else None,
        "text_query": pattern,
    }
