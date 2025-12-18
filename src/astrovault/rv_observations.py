"""Radial-velocity observations: exact milli-metres per second.

One row per measured velocity of a target with a spectrograph.
The instrument must actually be a spectrograph and not retired;
a linked exposure must belong to the same target and instrument,
and a linked candidate must orbit the same target, so a velocity
can never silently attach to the wrong star. One velocity per
target, instant, and instrument: a second reduction of the same
spectrum is a conflict, not a second data point for the
periodogram to double-count.

Velocities are stored as measured, in the spectrograph's own
frame as reduced by the caller: Astrovault applies no barycentric
correction, no zero-point alignment between instruments, and
no jitter term. A series mixing instruments therefore carries
whatever offsets the reductions left in it, and the
instrument filter on listing is how an operator isolates one
spectrograph's velocities before trusting a periodogram. The
uncertainty is required and positive because the periodogram
weights by it; a velocity without an uncertainty is a number
without a claim. Linking an exposure is optional provenance —
many velocities arrive from external reductions with no
Astrovault exposure — but when linked, target and instrument must
agree, so provenance cannot point at the wrong star. The
unique constraint is per target, instant, and instrument: two
spectrographs observing simultaneously is legitimate, while
the same spectrograph reporting two velocities for one instant
is a double reduction that would double-count in any fit.
Retired spectrographs take no new velocities, mirroring
throughput measurements; historical rows remain listed.

A velocity series is only as comparable as its reductions:
mixing instruments without zero-point alignment can inject a
step that a periodogram reads as a long period, which is why
the instrument filter exists on listing and why the candidate
link, not the instrument, is what ties velocities to a planet.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_exoplanets as vx
from astrovault.errors import conflict, state
from astrovault.facility_common import parse_at
from astrovault.registry_common import fetch_by_id, insert_audited_row, paged_table
from astrovault.store import Row, Store


def require_candidate_target(store: Store, candidate_code: str, target_code: str) -> Row:
    """Fetch a candidate and refuse it orbiting a different target."""
    candidate = store.fetch("planet_candidates", candidate_code, "candidate")
    if candidate["target_code"] != target_code:
        raise state(
            "candidate_target_mismatch",
            f"candidate {candidate_code} orbits {candidate['target_code']}, " f"not {target_code}",
        )
    return candidate


def enrich_rv(row: Row) -> Row:
    """Decimal m/s text beside the exact milli-units."""
    row["velocity_m_s"] = vn.format_milli(int(row["velocity_milli_m_s"]))
    row["uncertainty_m_s"] = vn.format_milli(int(row["uncertainty_milli_m_s"]))
    return row


def record_rv_observation(
    store: Store,
    *,
    actor: str,
    target_code: str,
    observed_at: str,
    velocity_m_s: str | int | None = None,
    velocity_milli_m_s: int | None = None,
    uncertainty_m_s: str | int | None = None,
    uncertainty_milli_m_s: int | None = None,
    instrument_code: str,
    candidate_code: str | None = None,
    exposure_id: int | None = None,
    notes: str = "",
) -> Row:
    """Record one radial velocity from a spectrograph, audited.

    Instrument kind and status, candidate orbit, and exposure
    provenance are all checked inside the write transaction,
    so the checks and the insert see the same database state.
    """
    actor = vt.require_actor(actor)
    target_code = vt.require_code(target_code, "target_code")
    instrument_code = vt.require_code(instrument_code, "instrument_code")
    candidate_code = vt.optional_code(candidate_code, "candidate_code")
    exposure_id = vn.optional_id(exposure_id, "exposure_id")
    values: dict[str, object] = {
        "target_code": target_code,
        "candidate_code": candidate_code,
        "observed_at": parse_at(observed_at, "observed_at"),
        "velocity_milli_m_s": vn.parse_exact_bounded(
            velocity_m_s,
            velocity_milli_m_s,
            vn.parse_decimal_milli,
            "velocity_m_s",
            minimum=-vx.MAX_VELOCITY_MILLI_M_S,
            maximum=vx.MAX_VELOCITY_MILLI_M_S,
        ),
        "uncertainty_milli_m_s": vn.parse_exact_bounded(
            uncertainty_m_s,
            uncertainty_milli_m_s,
            vn.parse_decimal_milli,
            "uncertainty_m_s",
            minimum=1,
            maximum=vx.MAX_VELOCITY_UNCERTAINTY_MILLI_M_S,
        ),
        "instrument_code": instrument_code,
        "exposure_id": exposure_id,
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        store.fetch("targets", target_code, "target")
        instrument = store.fetch("instruments", instrument_code, "instrument")
        if instrument["kind"] != "spectrograph":
            raise state(
                "instrument_not_spectrograph",
                f"instrument {instrument_code} is a {instrument['kind']}, "
                "not a spectrograph; it takes no radial velocities",
            )
        if instrument["status"] == "retired":
            raise state(
                "instrument_retired",
                f"instrument {instrument_code} is retired; it takes no radial velocities",
            )
        if candidate_code is not None:
            require_candidate_target(store, candidate_code, target_code)
        if exposure_id is not None:
            exposure = fetch_by_id(store, "exposures", exposure_id, "exposure")
            if exposure["target_code"] != target_code or (
                exposure["instrument_code"] != instrument_code
            ):
                raise state(
                    "exposure_mismatch",
                    f"exposure {exposure_id} is {exposure['target_code']} with "
                    f"{exposure['instrument_code']}, not {target_code} with "
                    f"{instrument_code}",
                )
        duplicate = store.query_one(
            "SELECT id FROM rv_observations WHERE target_code = ? "
            "AND observed_at = ? AND instrument_code = ?",
            (target_code, values["observed_at"], instrument_code),
        )
        if duplicate is not None:
            raise conflict(
                "rv_observation_exists",
                f"target {target_code} already has a velocity from "
                f"{instrument_code} at {values['observed_at']} (id {duplicate['id']})",
            )
        row = insert_audited_row(
            store,
            "rv_observations",
            values,
            actor,
            "rv-observation.record",
            target=target_code,
            instrument=instrument_code,
            observed_at=values["observed_at"],
            velocity_milli_m_s=values["velocity_milli_m_s"],
        )
        return enrich_rv(row)


def get_rv_observation(store: Store, observation_id: int) -> Row:
    """One velocity with decimal m/s text beside the milli-units.

    Both spellings travel together so a reader never has to
    divide by a thousand mentally, and a script never has to
    parse the decimal back into the exact stored integer.
    """
    row = fetch_by_id(
        store, "rv_observations", vn.require_id(observation_id, "id"), "rv_observation"
    )
    return enrich_rv(row)


def list_rv_observations(
    store: Store,
    *,
    target_code: str | None = None,
    candidate_code: str | None = None,
    instrument_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Paged velocities in time order, filterable by target/candidate.

    A named target, candidate, or instrument must exist, so a
    mistyped filter is not-found rather than an empty series
    that looks like a quiet star.
    """
    target_code = vt.optional_code(target_code, "target_code")
    if target_code is not None:
        store.fetch("targets", target_code, "target")
    candidate_code = vt.optional_code(candidate_code, "candidate_code")
    if candidate_code is not None:
        store.fetch("planet_candidates", candidate_code, "candidate")
    instrument_code = vt.optional_code(instrument_code, "instrument_code")
    if instrument_code is not None:
        store.fetch("instruments", instrument_code, "instrument")
    rows, total = paged_table(
        store,
        "rv_observations",
        equals={
            "target_code": target_code,
            "candidate_code": candidate_code,
            "instrument_code": instrument_code,
        },
        order_by="observed_at, id",
        page=(limit, offset),
    )
    return [enrich_rv(row) for row in rows], total


def rv_series(store: Store, target_code: str, candidate_code: str | None = None) -> list[Row]:
    """Every velocity for a target (optionally one candidate), in time order.

    The periodogram and phase fold consume the whole series, so this
    read is deliberately unpaged; the periodogram's own observation
    cap bounds what it will judge.
    """
    target_code = vt.require_code(target_code, "target_code")
    store.fetch("targets", target_code, "target")
    candidate_code = vt.optional_code(candidate_code, "candidate_code")
    if candidate_code is not None:
        require_candidate_target(store, candidate_code, target_code)
    return store.query(
        "SELECT * FROM rv_observations WHERE target_code = :target "
        "AND (:candidate IS NULL OR candidate_code = :candidate) "
        "ORDER BY observed_at, id",
        {"target": target_code, "candidate": candidate_code},
    )
