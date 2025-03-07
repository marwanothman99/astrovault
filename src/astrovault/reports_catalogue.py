"""Report catalogue: the declared list of reports and their filters.

The declaration lives in ``declarations_operations.REPORT_CATALOGUE``; this command
only presents it. A guard test compares the declared filters against
the actual parser flags for each ``report`` subcommand.
"""

from __future__ import annotations

from astrovault import reports_common as rp
from astrovault.declarations_operations import REPORT_CATALOGUE
from astrovault.store import Store


def report_catalogue(store: Store) -> dict[str, object]:
    """List every report with its summary and filter flags."""
    del store  # catalogue is declared, not read from the database
    records = [
        {"report": name, "summary": summary, "filters": list(filters)}
        for name, summary, filters in REPORT_CATALOGUE
    ]
    return rp.envelope(
        "catalogue",
        {},
        {"reports": len(records)},
        {"reports": rp.section(records, len(records), len(records), 0)},
    )
