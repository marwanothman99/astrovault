"""Shared asset-scope rules for maintenance, interlocks, and incidents.

One scope vocabulary everywhere: a site (covering every telescope it
hosts), one telescope, or one instrument. The scope code is validated
against the matching registry table here, once, instead of each safety
module restating the lookup; run-matching SQL likewise lives here so a
site-scoped window, interlock, or incident affects exactly the same runs
in every subsystem.
"""

from __future__ import annotations

from dataclasses import dataclass

from astrovault.declarations_operations import (
    ASSET_SCOPES,
    INCIDENT_OPEN_STATUSES,
)
from astrovault.store import Row, Store
from astrovault.validation_text import (
    optional_choice,
    optional_code,
    require_choice,
    require_code,
)

# scope_type -> (registry table, operator-facing label)
_SCOPE_TABLES = {
    "site": ("sites", "site"),
    "telescope": ("telescopes", "telescope"),
    "instrument": ("instruments", "instrument"),
}


@dataclass(frozen=True)
class AssetScope:
    """One scoped asset: a site, telescope, or instrument by code.

    Construction validates the pair's shape; existence is checked against
    the registry inside the write transaction by
    :func:`require_scope_asset`.
    """

    scope_type: str
    scope_code: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "scope_type", require_choice(self.scope_type, ASSET_SCOPES, "scope_type")
        )
        object.__setattr__(self, "scope_code", require_code(self.scope_code, "scope_code"))

    @property
    def label(self) -> str:
        return f"{self.scope_type} {self.scope_code}"

    @property
    def key(self) -> str:
        """Compact ``type:code`` form for audit details and config rows."""
        return f"{self.scope_type}:{self.scope_code}"


def optional_scope_filters(
    scope_type: str | None, scope_code: str | None
) -> tuple[str | None, str | None]:
    """Validate optional list filters for a scope pair; None means unfiltered."""
    return (
        optional_choice(scope_type, ASSET_SCOPES, "scope_type"),
        optional_code(scope_code, "scope_code"),
    )


def require_scope_asset(store: Store, scope: AssetScope) -> Row:
    """Fetch the scoped asset or raise the registry's typed not-found error."""
    table, label = _SCOPE_TABLES[scope.scope_type]
    return store.fetch(table, scope.scope_code, label)


def scope_match_sql(alias: str = "") -> str:
    """SQL fragment: a scoped row (``alias``) covers the bound run assets.

    Bind with ``RunAssets.scope_params``. A site scope matches through the
    run telescope's site, so site-wide safety state covers every telescope
    hosted there; an instrument scope only matches runs booking it.
    """
    return (
        f"(({alias}scope_type = 'site' AND {alias}scope_code = :scope_site) "
        f"OR ({alias}scope_type = 'telescope' AND {alias}scope_code = :scope_telescope) "
        f"OR (:scope_instrument IS NOT NULL AND {alias}scope_type = 'instrument' "
        f"AND {alias}scope_code = :scope_instrument))"
    )


@dataclass(frozen=True)
class RunAssets:
    """The assets one observing run occupies: its site, telescope, instrument."""

    site_code: str
    telescope_code: str
    instrument_code: str | None = None

    def scope_params(self) -> dict[str, object]:
        """Bound parameters for :func:`scope_match_sql`."""
        return {
            "scope_site": self.site_code,
            "scope_telescope": self.telescope_code,
            "scope_instrument": self.instrument_code,
        }


def runs_for_scope(
    store: Store,
    scope: AssetScope,
    *,
    statuses: tuple[str, ...],
    starts_at: str | None = None,
    ends_at: str | None = None,
) -> list[Row]:
    """Runs a scope covers, set-based, optionally overlapping a window.

    ``statuses`` comes only from declared vocabularies in domain code;
    every value is bound. Adjacency is not overlap.
    """
    placeholders = ", ".join(f":status_{index}" for index in range(len(statuses)))
    params: dict[str, object] = {
        "scope_type": scope.scope_type,
        "scope_code": scope.scope_code,
        "starts_at": starts_at,
        "ends_at": ends_at,
    }
    params.update({f"status_{index}": status for index, status in enumerate(statuses)})
    return [
        dict(row)
        for row in store.conn.execute(
            "SELECT r.code, r.status, r.telescope_code, r.instrument_code, "  # noqa: S608
            "r.starts_at, r.ends_at FROM observing_runs r "
            "JOIN telescopes t ON t.code = r.telescope_code "
            "WHERE ((:scope_type = 'site' AND t.site_code = :scope_code) "
            "OR (:scope_type = 'telescope' AND r.telescope_code = :scope_code) "
            "OR (:scope_type = 'instrument' AND r.instrument_code = :scope_code)) "
            f"AND r.status IN ({placeholders}) "
            "AND (:starts_at IS NULL OR (r.starts_at < :ends_at AND r.ends_at > :starts_at)) "
            "ORDER BY r.starts_at, r.code",
            params,
        ).fetchall()
    ]


def run_matches_scope(run: Row, site_code: str, scope: AssetScope) -> bool:
    """True when one already-fetched run is covered by the given scope."""
    covered = {
        "site": site_code,
        "telescope": run["telescope_code"],
        "instrument": run["instrument_code"],
    }
    return bool(covered[scope.scope_type] == scope.scope_code)


def safety_counts(store: Store) -> dict[str, int]:
    """Headline safety state for metrics and health, in one query."""
    open_placeholders = ", ".join("?" for _ in INCIDENT_OPEN_STATUSES)
    row = store.query_one(
        "SELECT "  # noqa: S608 - placeholder count from a declared tuple
        f"(SELECT COUNT(*) FROM incidents WHERE status IN ({open_placeholders})) "
        "AS open_incidents, "
        "(SELECT COUNT(*) FROM safety_interlocks WHERE status = 'engaged') "
        "AS engaged_interlocks, "
        "(SELECT COUNT(*) FROM maintenance_windows WHERE status = 'active') "
        "AS active_maintenance_windows, "
        "(SELECT COUNT(*) FROM maintenance_windows WHERE status = 'planned') "
        "AS planned_maintenance_windows",
        INCIDENT_OPEN_STATUSES,
    )
    return {key: int(value) for key, value in (row or {}).items()}
