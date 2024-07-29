"""The night log: append-only entries per site and date.

Entries are immutable by construction and by enforcement: this module
exposes no update or delete, the CLI registers none, and database
triggers (migration 9) refuse UPDATE/DELETE on the table outright. A
mistake is corrected by a new entry referencing the original
(``corrects_entry_id``), so the log always shows what was believed at
the time and what replaced it.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import staff as staff_domain
from astrovault import validation as v
from astrovault.declarations import NIGHT_LOG_CATEGORIES
from astrovault.errors import ConflictError, NotFoundError
from astrovault.store import Row, Store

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
    actor = v.require_actor(actor)
    site_code = v.require_code(site_code, "site_code")
    author_staff_code = v.require_code(author_staff_code, "author_staff_code")
    corrects = v.optional_int(corrects_entry_id, "corrects_entry_id", minimum=1, maximum=10**12)
    values: dict[str, object] = {
        "site_code": site_code,
        "log_date": (
            v.parse_date(log_date, "log_date").isoformat()
            if log_date
            else v.utc_now().date().isoformat()
        ),
        "author_staff_code": author_staff_code,
        "category": v.require_choice(category, NIGHT_LOG_CATEGORIES, "category"),
        "text": v.require_text(text, "text", max_length=4000),
        "corrects_entry_id": corrects,
    }
    with store.transaction():
        store.fetch("sites", site_code, "site")
        staff_domain.require_active_staff(store, author_staff_code)
        if corrects is not None:
            original = rc.fetch_by_id(store, "night_log_entries", corrects, "night_log_entry")
            if original["site_code"] != site_code:
                raise ConflictError(
                    f"entry {original['id']} belongs to site {original['site_code']}; "
                    f"a correction at {site_code} cannot reference it",
                    code="night_log_correction_site_mismatch",
                )
        entry_id = rc.insert_row(store, "night_log_entries", values, stamp_updated=False)
        store.audit(
            actor,
            "night_log_entry.create",
            "night_log_entry",
            str(entry_id),
            {
                "site": site_code,
                "author": author_staff_code,
                "category": values["category"],
                "corrects": values["corrects_entry_id"],
            },
        )
        return get_entry(store, entry_id)


def get_entry(store: Store, entry_id: int) -> Row:
    entry_id = v.require_int(entry_id, "entry_id", minimum=1, maximum=10**12)
    row = store.query_one(f"{_SELECT} WHERE e.id = ?", (entry_id,))
    if row is None:
        raise NotFoundError(
            f"night_log_entry not found: {entry_id}", code="night_log_entry_not_found"
        )
    return _enrich(row)


def list_entries(
    store: Store,
    *,
    site_code: str | None = None,
    log_date: str | None = None,
    author_staff_code: str | None = None,
    category: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    rows, total = rc.paged_rows(
        store,
        select=(
            "e.*, (SELECT GROUP_CONCAT(c.id) FROM night_log_entries c "
            "WHERE c.corrects_entry_id = e.id) AS corrected_by_entry_ids"
        ),
        from_sql="FROM night_log_entries e",
        where=(
            "WHERE (:site IS NULL OR e.site_code = :site) "
            "AND (:log_date IS NULL OR e.log_date = :log_date) "
            "AND (:author IS NULL OR e.author_staff_code = :author) "
            "AND (:category IS NULL OR e.category = :category)"
        ),
        params={
            "site": v.optional_code(site_code, "site_code"),
            "log_date": v.optional_date(log_date, "log_date"),
            "author": v.optional_code(author_staff_code, "author_staff_code"),
            "category": v.optional_choice(category, NIGHT_LOG_CATEGORIES, "category"),
        },
        order_by="e.log_date, e.id",
        limit=limit,
        offset=offset,
    )
    return [_enrich(row) for row in rows], total
