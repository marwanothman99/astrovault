"""Declared boundary for the generic registry helpers.

This module is the public import surface the domain modules use
(``from astrovault import registry_common as rc``); the
implementations live at their seams in ``registry_tables``
(allowlists), ``registry_write`` (insert/update/fetch),
``registry_status`` (lifecycle transitions), ``registry_list``
(set-based paging), and ``registry_columns`` (search/filter
allowlists). The boundary exists so a split for file size does not
churn every domain import, and it is documented here rather than
being a silent facade: new code may import the seam module
directly, and nothing but re-exports may ever live in this file.
"""

from __future__ import annotations

from astrovault.registry_columns import _EQUALITY_COLUMNS, _SEARCH_COLUMNS
from astrovault.registry_list import (
    Page,
    equals_clauses,
    list_child_rows,
    list_entities,
    list_rows,
    page_bounds,
    paged_rows,
    paged_table,
)
from astrovault.registry_status import (
    StatusGuard,
    TransitionCheck,
    check_transition,
    set_status,
    transition,
)
from astrovault.registry_tables import (
    _CHILD_PARENTS,
    _COLUMN_RE,
    _ID_TABLES,
    _INSERT_TABLES,
    _UPDATE_KEYS,
    MAX_PAGE_SIZE,
)
from astrovault.registry_write import (
    add_notes_change,
    apply_update,
    coded_values,
    ensure_absent,
    fetch_by_id,
    insert_audited_row,
    insert_link_row,
    insert_row,
    now_text,
    require_changes,
    update_row,
)

__all__ = [
    "MAX_PAGE_SIZE",
    "_CHILD_PARENTS",
    "_COLUMN_RE",
    "_EQUALITY_COLUMNS",
    "_ID_TABLES",
    "_INSERT_TABLES",
    "_SEARCH_COLUMNS",
    "_UPDATE_KEYS",
    "Page",
    "StatusGuard",
    "TransitionCheck",
    "add_notes_change",
    "apply_update",
    "check_transition",
    "coded_values",
    "ensure_absent",
    "equals_clauses",
    "fetch_by_id",
    "insert_audited_row",
    "insert_link_row",
    "insert_row",
    "list_child_rows",
    "list_entities",
    "list_rows",
    "now_text",
    "page_bounds",
    "paged_rows",
    "paged_table",
    "require_changes",
    "set_status",
    "transition",
    "update_row",
]
