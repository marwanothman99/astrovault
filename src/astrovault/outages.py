"""Power outage events and the runs they interrupted.

An outage is recorded at a site with a declared cause and the power
systems it affected (each must belong to that site). It starts
``ongoing`` and ends exactly once; duration is whole minutes between
the minute-aligned instants, derived on read — for an ongoing outage,
to ``--as-of`` (default now). Runs interrupted are derived by overlap,
never stored: non-cancelled runs on telescopes at the site whose
window overlaps the outage window (adjacency is not overlap). A
scheduled run that merely overlapped counts, because the outage is
what the operator must explain; cancelled runs were never going to
observe and do not count.
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault import vocab_facilities as vfac
from astrovault.errors import conflict, refuse, state
from astrovault.facility_common import optional_at, parse_at
from astrovault.registry_list import Page
from astrovault.registry_shapes import inserter, read_shapes
from astrovault.registry_write import insert_row, now_text, update_row
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_datetime

_insert = inserter("outage_events", "outage")


def _duration_minutes(started_at: str, ended_at: str) -> int:
    start = parse_datetime(started_at, "started_at")
    end = parse_datetime(ended_at, "ended_at")
    return int((end - start).total_seconds()) // 60


def _affected_systems(store: Store, outage_code: str) -> list[str]:
    rows = store.query(
        "SELECT power_system_code FROM outage_affected_systems "
        "WHERE outage_code = ? ORDER BY power_system_code",
        (outage_code,),
    )
    return [str(row["power_system_code"]) for row in rows]


def _interrupted_runs(store: Store, outage: Row, until: str) -> list[Row]:
    return store.query(
        "SELECT r.code, r.status, r.telescope_code, r.starts_at, r.ends_at "
        "FROM observing_runs r JOIN telescopes t ON t.code = r.telescope_code "
        "WHERE t.site_code = ? AND r.status != 'cancelled' "
        "AND r.starts_at < ? AND r.ends_at > ? ORDER BY r.starts_at, r.code",
        (outage["site_code"], until, outage["started_at"]),
    )


def enrich_outage(store: Store, row: Row, *, as_of: str | None = None) -> Row:
    """Attach duration, affected systems, and interrupted runs."""
    until = str(row["ended_at"]) if row["ended_at"] else (as_of or now_text())
    # A future-dated ongoing outage has run for zero minutes so far;
    # clamp instead of reporting a negative duration.
    until = max(until, str(row["started_at"]))
    row["duration_minutes"] = _duration_minutes(str(row["started_at"]), until)
    row["duration_as_of"] = until if not row["ended_at"] else None
    row["affected_power_systems"] = _affected_systems(store, str(row["code"]))
    runs = _interrupted_runs(store, row, until)
    row["interrupted_run_count"] = len(runs)
    row["interrupted_runs"] = runs
    return row


def create_outage(
    store: Store,
    *,
    actor: str,
    code: str,
    site_code: str,
    started_at: str,
    cause: str,
    ended_at: str | None = None,
    power_system_codes: tuple[str, ...] = (),
    notes: str = "",
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    site_code = vt.require_code(site_code, "site_code")
    started = parse_at(started_at, "started_at")
    ended = parse_at(ended_at, "ended_at") if ended_at else None
    if ended is not None and ended <= started:
        raise refuse(
            "invalid_time_window",
            f"ended_at {ended} must be after started_at {started}",
        )
    cause = vt.require_choice(cause, vfac.OUTAGE_CAUSES, "cause")
    systems = tuple(
        dict.fromkeys(vt.require_code(item, "power_system_code") for item in power_system_codes)
    )
    values: dict[str, object] = {
        "code": code,
        "site_code": site_code,
        "status": "ended" if ended else "ongoing",
        "started_at": started,
        "ended_at": ended,
        "cause": cause,
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        store.fetch("sites", site_code, "site")
        for system_code in systems:
            system = store.fetch("power_systems", system_code, "power_system")
            if system["site_code"] != site_code:
                raise conflict(
                    "power_system_site_mismatch",
                    f"power system {system_code} is at {system['site_code']}, " f"not {site_code}",
                )
        _insert(store, values, actor, site=site_code, cause=cause)
        for system_code in systems:
            insert_row(
                store,
                "outage_affected_systems",
                {"outage_code": code, "power_system_code": system_code},
                stamp_created=False,
                stamp_updated=False,
            )
    return get_outage(store, code)


def get_outage(store: Store, code: str, *, as_of: str | None = None) -> Row:
    code = vt.require_code(code)
    moment = optional_at(as_of, "as_of")
    return enrich_outage(store, store.fetch("outage_events", code, "outage"), as_of=moment)


_read_outages, _list_outages = read_shapes(
    "outage_events",
    "outage",
    vfac.OUTAGE_STATUSES,
    ("code", "cause"),
    filters=(("site_code", None), ("cause", vfac.OUTAGE_CAUSES)),
)


def list_outages(
    store: Store, page: Page | None = None, **filters: object
) -> tuple[list[Row], int]:
    """Paged outages with duration/interrupted counts attached."""
    rows, total = _list_outages(store, page, **filters)
    return [enrich_outage(store, row) for row in rows], total


def end_outage(
    store: Store, *, actor: str, code: str, ended_at: str | None = None, cause: str | None = None
) -> Row:
    """End an ongoing outage exactly once, optionally revising cause."""
    actor, code = vt.require_actor_code(actor, code)
    ended = parse_at(ended_at, "ended_at") if ended_at else now_text()
    revised = vt.optional_choice(cause, vfac.OUTAGE_CAUSES, "cause")
    with store.transaction():
        outage = store.fetch("outage_events", code, "outage")
        if outage["status"] != "ongoing":
            raise state("outage_already_ended", f"outage {code} already ended")
        if ended <= str(outage["started_at"]):
            raise refuse(
                "invalid_time_window",
                f"ended_at {ended} must be after started_at {outage['started_at']}",
            )
        values: dict[str, object] = {"status": "ended", "ended_at": ended}
        if revised is not None:
            values["cause"] = revised
        update_row(store, "outage_events", code, values)
        store.audit_action(
            actor, "outage.end", code, ended_at=ended, cause=revised or outage["cause"]
        )
    return get_outage(store, code)
