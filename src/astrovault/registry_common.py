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

A declared boundary, not a facade of convenience
------------------------------------------------
This module re-exports the registry helpers from the seam
modules they were split into -- tables, columns, writes,
status, lists -- because over a hundred callers import them
through this name, and rewriting every import in the split
commit would have buried the refactor's real diff under
mechanical churn. The boundary is declared and documented
here, which is what distinguishes it from a facade that exists
to avoid deciding where things live: the decision is made, the
seam modules are the homes, and new code may import from them
directly. The re-export list is computed from the imports
themselves, so it cannot drift from what is actually bound.

What does not belong here
-------------------------
Domain rules never enter this layer. The registry helpers know
tables, columns, statuses as words, and audit shapes; they do
not know what a telescope is or when an instrument may retire.
A helper that needs domain knowledge belongs in the domain
module, and the pressure to put it here -- because everything
imports this -- is exactly the pressure the split relieved.

Importing from the seams
-----------------------
New modules are free to import helpers from their seam modules
directly, and several do where the dependency is narrow. The
boundary exists for the hundred existing callers and for
readers who want the whole registry surface in one place; it
is not a requirement that every import route through it. What
is required is that a helper's home is its seam module, so the
boundary never becomes the place behaviour hides.

The boundary list cannot drift
-----------------------------
Because the export list is computed from the imports, adding a
helper to a seam module and importing it here exports it, and
removing the import unexports it. There is no second list to
forget, which is the usual way boundaries rot.
"""




from __future__ import annotations

from astrovault.registry_columns import (
    _EQUALITY_COLUMNS as _EQUALITY_COLUMNS,
)
from astrovault.registry_columns import (
    _SEARCH_COLUMNS as _SEARCH_COLUMNS,
)
from astrovault.registry_list import (
    Page as Page,
)
from astrovault.registry_list import (
    equals_clauses as equals_clauses,
)
from astrovault.registry_list import (
    list_child_rows as list_child_rows,
)
from astrovault.registry_list import (
    list_entities as list_entities,
)
from astrovault.registry_list import (
    list_rows as list_rows,
)
from astrovault.registry_list import (
    page_bounds as page_bounds,
)
from astrovault.registry_list import (
    paged_rows as paged_rows,
)
from astrovault.registry_list import (
    paged_table as paged_table,
)
from astrovault.registry_status import (
    StatusGuard as StatusGuard,
)
from astrovault.registry_status import (
    TransitionCheck as TransitionCheck,
)
from astrovault.registry_status import (
    check_transition as check_transition,
)
from astrovault.registry_status import (
    set_status as set_status,
)
from astrovault.registry_status import (
    transition as transition,
)
from astrovault.registry_tables import (
    _CHILD_PARENTS as _CHILD_PARENTS,
)
from astrovault.registry_tables import (
    _COLUMN_RE as _COLUMN_RE,
)
from astrovault.registry_tables import (
    _ID_TABLES as _ID_TABLES,
)
from astrovault.registry_tables import (
    _INSERT_TABLES as _INSERT_TABLES,
)
from astrovault.registry_tables import (
    _UPDATE_KEYS as _UPDATE_KEYS,
)
from astrovault.registry_tables import (
    MAX_PAGE_SIZE as MAX_PAGE_SIZE,
)
from astrovault.registry_write import (
    add_notes_change as add_notes_change,
)
from astrovault.registry_write import (
    apply_id_update as apply_id_update,
)
from astrovault.registry_write import (
    apply_notes_update as apply_notes_update,
)
from astrovault.registry_write import (
    apply_update as apply_update,
)
from astrovault.registry_write import (
    coded_values as coded_values,
)
from astrovault.registry_write import (
    delete_id_row as delete_id_row,
)
from astrovault.registry_write import (
    ensure_absent as ensure_absent,
)
from astrovault.registry_write import (
    fetch_by_id as fetch_by_id,
)
from astrovault.registry_write import (
    insert_audited_row as insert_audited_row,
)
from astrovault.registry_write import (
    insert_link_row as insert_link_row,
)
from astrovault.registry_write import (
    insert_row as insert_row,
)
from astrovault.registry_write import (
    now_text as now_text,
)
from astrovault.registry_write import (
    require_changes as require_changes,
)
from astrovault.registry_write import (
    update_row as update_row,
)

__all__ = sorted(name for name in globals() if not name.startswith("__"))
