"""Health and version reporting for operators and container probes."""

from __future__ import annotations

from astrovault import __version__
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store


def health(store: Store) -> dict[str, object]:
    counts = store.query_one(
        "SELECT (SELECT COUNT(*) FROM sites) AS sites, "
        "(SELECT COUNT(*) FROM telescopes) AS telescopes, "
        "(SELECT COUNT(*) FROM instruments) AS instruments, "
        "(SELECT COUNT(*) FROM investigators) AS investigators, "
        "(SELECT COUNT(*) FROM institutions) AS institutions, "
        "(SELECT COUNT(*) FROM observing_cycles) AS cycles, "
        "(SELECT COUNT(*) FROM proposals) AS proposals, "
        "(SELECT COUNT(*) FROM reviews) AS reviews, "
        "(SELECT COUNT(*) FROM allocations) AS allocations"
    )
    return {
        "status": "ok",
        "version": __version__,
        "schema_version": store.schema_version(),
        "latest_schema_version": LATEST_VERSION,
        "counts": counts or {},
    }
