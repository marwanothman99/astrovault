"""Planet candidates: periodic signals attached to catalogue targets.

Creation validates the ephemeris bounds declared in
``vocab_exoplanets`` and writes ephemeris version 1 beside the
candidate in the same transaction, so the history is complete from
birth. The candidate row mirrors the latest version's period and
epoch; those two fields change only by applying a refinement (see
``transit_observations``), never by a generic update, so a stored
prediction can always be traced to a version. Name, duration,
depth, discovery method, and notes are ordinary corrections.

The split between descriptive fields and the ephemeris is the
integrity rule of this module. A name, duration, depth, or
discovery method can be corrected in place because no past
prediction depended on the old spelling; a period or epoch
cannot, because every predicted window, stored centre offset,
and observing decision made under it would silently change
meaning. Hence ``update_candidate`` refuses ephemeris fields by
not accepting them at all, and the refinement path appends a
version instead. Creation likewise writes version 1 beside the
candidate, so "the ephemeris as first announced" is always
recoverable even after a dozen refinements. A candidate may be
created directly as confirmed or false-positive when the
network adopts a published result rather than discovering the
signal itself; the lifecycle transitions then govern later
changes. Retired targets accept no new candidates — a target
withdrawn from the catalogue should not quietly acquire new
science — but existing candidates on a target that later
retires keep their history and remain queryable. Listing
filters by target and discovery method beside the shared
status/search paging, and a named target must exist, so a typo
reads as not-found rather than as an empty sky.

Adopting a published candidate is a first-class path: create
directly as confirmed with the discovery method the literature
used, and the version-1 ephemeris is the published one, so
later refinements from network observations diff against the
literature values rather than against a local rediscovery.
The reverse adoption — a candidate the network refutes —
ends as false-positive with its observations intact, which is
the record that stops a future survey, or a future operator,
from spending telescope time on the same signal again.
Duration and depth are descriptive because they are
properties of the planet-star geometry, not of the clock;
correcting them does not invalidate a single predicted
window, while correcting the period invalidates all of them.
That asymmetry is the whole reason the update surface is
shaped the way it is, and why the CLI mirrors it exactly.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_exoplanets as vx
from astrovault.errors import state
from astrovault.registry_list import Page
from astrovault.registry_shapes import entity_shapes
from astrovault.registry_write import (
    add_notes_change,
    apply_update,
    coded_values,
    ensure_absent,
    insert_row,
    require_changes,
)
from astrovault.store import Row, Store


def enrich_candidate(row: Row) -> Row:
    """Decimal-day text beside the exact micro-day ephemeris."""
    row["period_days"] = vn.format_micro(int(row["period_micro_days"]))
    row["epoch_days"] = vn.format_micro(int(row["epoch_micro_days"]))
    row["period_uncertainty_days"] = vn.format_micro(int(row["period_uncertainty_micro_days"]))
    row["epoch_uncertainty_days"] = vn.format_micro(int(row["epoch_uncertainty_micro_days"]))
    return row


def _ephemeris_values(
    *,
    period_days: str | int | None,
    period_micro_days: int | None,
    period_uncertainty_micro_days: int,
    epoch_days: str | int | None,
    epoch_micro_days: int | None,
    epoch_uncertainty_micro_days: int,
) -> dict[str, object]:
    """Validate period/epoch and uncertainties as exact micro-days.

    Decimal-day text and integer micro-days are alternative
    spellings of the same quantity; giving both is ambiguous and
    refused by the shared exact-unit parser. Period uncertainty
    may not exceed half the period: beyond that the cycle count
    itself is ambiguous and the ephemeris is not a prediction.
    """
    period = vn.parse_exact_bounded(
        period_days,
        period_micro_days,
        vn.parse_decimal_micro,
        "period_days",
        minimum=vx.MIN_PERIOD_MICRO_DAYS,
        maximum=vx.MAX_PERIOD_MICRO_DAYS,
    )
    period_uncertainty = vn.require_int(
        period_uncertainty_micro_days,
        "period_uncertainty_micro_days",
        minimum=0,
        maximum=period // 2,
    )
    return {
        "period_micro_days": period,
        "period_uncertainty_micro_days": period_uncertainty,
        "epoch_micro_days": vn.parse_exact_bounded(
            epoch_days,
            epoch_micro_days,
            vn.parse_decimal_micro,
            "epoch_days",
            minimum=vx.MIN_EPOCH_MICRO_DAYS,
            maximum=vx.MAX_EPOCH_MICRO_DAYS,
        ),
        "epoch_uncertainty_micro_days": vn.require_int(
            epoch_uncertainty_micro_days,
            "epoch_uncertainty_micro_days",
            minimum=0,
            maximum=vx.MAX_EPOCH_UNCERTAINTY_MICRO_DAYS,
        ),
    }


def create_candidate(
    store: Store,
    *,
    actor: str,
    code: str,
    target_code: str,
    name: str,
    period_days: str | int | None = None,
    period_micro_days: int | None = None,
    period_uncertainty_micro_days: int = 0,
    epoch_days: str | int | None = None,
    epoch_micro_days: int | None = None,
    epoch_uncertainty_micro_days: int = 0,
    duration_minutes: int,
    depth_ppm: int,
    discovery_method: str = "transit",
    status: str = "candidate",
    notes: str = "",
) -> Row:
    """Create a candidate and its initial ephemeris version atomically.

    The target must exist and not be retired. The audit detail
    carries the period and epoch so the announcement values are
    in the trail even before the version row is consulted.
    """
    actor, code = vt.require_actor_code(actor, code)
    target_code = vt.require_code(target_code, "target_code")
    values = coded_values(
        code,
        status=vt.require_choice(status, vx.CANDIDATE_STATUSES, "status"),
        target_code=target_code,
        name=vt.require_text(name, "name"),
        **_ephemeris_values(
            period_days=period_days,
            period_micro_days=period_micro_days,
            period_uncertainty_micro_days=period_uncertainty_micro_days,
            epoch_days=epoch_days,
            epoch_micro_days=epoch_micro_days,
            epoch_uncertainty_micro_days=epoch_uncertainty_micro_days,
        ),
        duration_minutes=vn.require_int(
            duration_minutes,
            "duration_minutes",
            minimum=vx.MIN_DURATION_MINUTES,
            maximum=vx.MAX_DURATION_MINUTES,
        ),
        depth_ppm=vn.require_int(
            depth_ppm, "depth_ppm", minimum=vx.MIN_DEPTH_PPM, maximum=vx.MAX_DEPTH_PPM
        ),
        discovery_method=vt.require_choice(
            discovery_method, vx.DISCOVERY_METHODS, "discovery_method"
        ),
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        target = store.fetch("targets", target_code, "target")
        if target["status"] == "retired":
            raise state(
                "target_retired",
                f"target {target_code} is retired; it takes no new planet candidates",
            )
        ensure_absent(store, "planet_candidates", code, "candidate")
        insert_row(store, "planet_candidates", values)
        insert_row(
            store,
            "ephemeris_versions",
            {
                "candidate_code": code,
                "version": 1,
                "period_micro_days": values["period_micro_days"],
                "period_uncertainty_micro_days": values["period_uncertainty_micro_days"],
                "epoch_micro_days": values["epoch_micro_days"],
                "epoch_uncertainty_micro_days": values["epoch_uncertainty_micro_days"],
                "source": "initial",
                "observation_count": 0,
                "rms_milli_minutes": None,
                "applied_by": actor,
                "notes": "",
            },
            stamp_updated=False,
        )
        store.audit_action(
            actor,
            "candidate.create",
            code,
            target=target_code,
            period_micro_days=values["period_micro_days"],
            epoch_micro_days=values["epoch_micro_days"],
            discovery_method=values["discovery_method"],
        )
        return enrich_candidate(store.fetch("planet_candidates", code, "candidate"))


def get_candidate(store: Store, code: str) -> Row:
    """One candidate with decimal-day text and current version number.

    The version number is the count of ephemeris versions, so
    it also tells the reader how many refinements have been
    applied since announcement without a second query.
    """
    row = enrich_candidate(store.fetch("planet_candidates", vt.require_code(code), "candidate"))
    latest = store.query_one(
        "SELECT MAX(version) AS v FROM ephemeris_versions WHERE candidate_code = ?",
        (row["code"],),
    )
    row["ephemeris_version"] = int(latest["v"]) if latest and latest["v"] is not None else None
    return row


def update_candidate(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str | None = None,
    duration_minutes: int | None = None,
    depth_ppm: int | None = None,
    discovery_method: str | None = None,
    notes: str | None = None,
) -> Row:
    """Correct descriptive fields; period/epoch move only by refinement."""
    actor, code = vt.require_actor_code(actor, code)
    changes: dict[str, object] = {}
    if name is not None:
        changes["name"] = vt.require_text(name, "name")
    if duration_minutes is not None:
        changes["duration_minutes"] = vn.require_int(
            duration_minutes,
            "duration_minutes",
            minimum=vx.MIN_DURATION_MINUTES,
            maximum=vx.MAX_DURATION_MINUTES,
        )
    if depth_ppm is not None:
        changes["depth_ppm"] = vn.require_int(
            depth_ppm, "depth_ppm", minimum=vx.MIN_DEPTH_PPM, maximum=vx.MAX_DEPTH_PPM
        )
    if discovery_method is not None:
        changes["discovery_method"] = vt.require_choice(
            discovery_method, vx.DISCOVERY_METHODS, "discovery_method"
        )
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        store.fetch("planet_candidates", code, "candidate")
        row = apply_update(
            store,
            actor,
            code,
            changes,
            "candidate.update",
            {"fields": sorted(changes)},
            table="planet_candidates",
            label="candidate",
        )
        return enrich_candidate(row)


_shaped_get, _list_candidates, _set_candidate_status = entity_shapes(
    "planet_candidates",
    "candidate",
    vx.CANDIDATE_STATUSES,
    vx.CANDIDATE_TRANSITIONS,
    ("code", "name"),
    enrich=enrich_candidate,
    filters=(
        ("target_code", None),
        ("discovery_method", vx.DISCOVERY_METHODS),
    ),
    parent=("target_code", "targets", "target"),
)


def list_candidates(
    store: Store, page: Page | None = None, **filters: object
) -> tuple[list[Row], int]:
    """Paged candidates, filterable by target and discovery method.

    A named target must exist; discovery method is a declared
    vocabulary value, so a misspelling is a validation error
    rather than an empty list that looks like no candidates.
    """
    return _list_candidates(store, page, **filters)


def set_candidate_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    """Move a candidate through its declared lifecycle, audited.

    Status changes do not touch the ephemeris or its history:
    a confirmed planet keeps the version chain that got it
    there, and a false positive keeps the record that refutes
    it for the next survey that redetects the signal.
    """
    return _set_candidate_status(store, actor=actor, code=code, status=status)
