"""Eclipsing-binary minima: timing, O-C residuals, refinement.

An eclipse event is one timed minimum, primary or secondary,
with its timing uncertainty and depth when measured. O-C work
needs a stated ephemeris -- period and epoch -- from which each
event's cycle number is the nearest integer and the residual is
observed minus calculated, exact in seconds because instants
are minute-aligned and the period is integer micro-days.
Refinement is the transit ephemeris fit wearing eclipse words:
the shared exact Fraction line over (cycle, observed seconds),
suggesting a period and epoch the operator may adopt; nothing
is applied automatically, because an eclipsing binary's period
history belongs to the operator's judgement, and a suggestion
with its RMS is the honest output. Primary and secondary minima
are never mixed in one fit: they are half a cycle apart in
shape even when they are half a cycle apart in time.

Timing is the observation
-------------------------
An eclipse event is a timed minimum: the instant is the
measurement, with its uncertainty and depth when known. Primary
and secondary minima are different events half a cycle apart in
shape even when they are half a cycle apart in time, and they
are never mixed in one O-C or refinement fit, because a
secondary minimum's timing carries the orbit's eccentricity
information precisely by differing from the primary's. The kind
is therefore part of every event's identity and every fit's
selection, not a label applied afterwards.

O-C exactness
-------------
Cycle numbers are nearest integers against the stated
ephemeris and residuals are exact in seconds: instants are
minute-aligned, the period is integer micro-days, and the
residual fraction is reported beside its rounded seconds so a
half-second residual is visible. Refinement fits cycle against
observed seconds with the shared exact line and suggests a
period and epoch with residual RMS; it applies nothing. An
eclipsing binary's period history -- apsidal motion, mass
transfer, a third body -- is science the operator interprets,
and an automatically applied refinement would erase the very
signal O-C work exists to reveal.

Depth and uncertainty are optional, timing is not
------------------------------------------------
An event may be recorded with only its instant and kind, when
that is all the observer measured; depth and timing uncertainty
join when known. Optional fields are null, never zero, because
a depth of zero is a claim that nothing eclipsed and an
uncertainty of zero is a claim of perfect timing, and both
claims would poison any later fit that read them literally.
The instrument, when named, must be a photometry instrument:
a minimum timed by eye is recorded without one, honestly,
rather than attributed to whatever camera was mounted.

Uncertainty bounds are sanity rails
----------------------------------
Timing uncertainty is bounded between a second and a day:
below a second is a claim no eclipse timing makes, above a
day is not a timing at all. The bounds catch unit slips --
minutes entered as seconds -- while admitting every real
measurement.

Refinement suggests, the operator adopts
----------------------------------------
The refined ephemeris is a suggestion with its RMS, never an
applied change. Adopting it is an operator act recorded where
ephemerides live, so the history of what was believed when
remains reconstructable from the audit trail.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fractions import Fraction

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_photometry as vp
from astrovault.errors import conflict, state
from astrovault.exact_fit import fit_line
from astrovault.facility_common import parse_at
from astrovault.periodogram_report import period_bound
from astrovault.photometry_common import require_photometry_instrument
from astrovault.registry_common import insert_audited_row
from astrovault.registry_shapes import child_lister
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _seconds(moment: datetime) -> int:
    delta = moment - _EPOCH
    return delta.days * 86_400 + delta.seconds


def enrich_event(row: Row) -> Row:
    """Decimal depth text beside the stored milli-magnitude depth."""
    depth = row.get("depth_milli")
    row["depth"] = vn.format_milli(int(depth)) if depth is not None else None
    return row


def record_eclipse(
    store: Store,
    *,
    actor: str,
    target_code: str,
    observed_at: str,
    kind: str = "primary",
    uncertainty_seconds: int | None = None,
    depth: str | int | None = None,
    depth_milli: int | None = None,
    instrument_code: str | None = None,
    notes: str = "",
) -> Row:
    """Record one timed eclipse minimum, audited."""
    actor = vt.require_actor(actor)
    target_code = vt.require_code(target_code, "target_code")
    instrument_code = vt.optional_code(instrument_code, "instrument_code")
    instant = parse_at(observed_at, "observed_at")
    depth_value: int | None = None
    if depth is not None or depth_milli is not None:
        depth_value = vn.parse_exact_bounded(
            depth,
            depth_milli,
            vn.parse_decimal_milli,
            "depth",
            minimum=vp.MIN_DEPTH_MILLI,
            maximum=vp.MAX_DEPTH_MILLI,
        )
    values: dict[str, object] = {
        "target_code": target_code,
        "observed_at": instant,
        "kind": vt.require_choice(kind, vp.ECLIPSE_KINDS, "kind"),
        "uncertainty_seconds": vn.optional_int(
            uncertainty_seconds,
            "uncertainty_seconds",
            minimum=vp.MIN_ECLIPSE_UNCERTAINTY_SECONDS,
            maximum=vp.MAX_ECLIPSE_UNCERTAINTY_SECONDS,
        ),
        "depth_milli": depth_value,
        "instrument_code": instrument_code,
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        store.fetch("targets", target_code, "target")
        if instrument_code is not None:
            require_photometry_instrument(store, instrument_code, "eclipse timings")
        duplicate = store.query_one(
            "SELECT id FROM eclipse_events WHERE target_code = ? AND observed_at = ? "
            "AND kind = ?",
            (target_code, instant, values["kind"]),
        )
        if duplicate is not None:
            raise conflict(
                "eclipse_event_exists",
                f"{target_code} already has a {values['kind']} eclipse at {instant} "
                f"(id {duplicate['id']})",
            )
        row = insert_audited_row(
            store,
            "eclipse_events",
            values,
            actor,
            "lightcurve.eclipse-record",
            target=target_code,
            kind=values["kind"],
        )
        return enrich_event(row)


list_eclipses = child_lister(
    "eclipse_events",
    "observed_at, id",
    (("target_code", None), ("kind", vp.ECLIPSE_KINDS)),
    parent=("target_code", "targets", "target"),
    enrich=enrich_event,
)


def _events(store: Store, target_code: str, kind: str) -> list[Row]:
    target_code = vt.require_code(target_code, "target_code")
    store.fetch("targets", target_code, "target")
    return store.query(
        "SELECT * FROM eclipse_events WHERE target_code = ? AND kind = ? "
        "ORDER BY observed_at, id",
        (target_code, vt.require_choice(kind, vp.ECLIPSE_KINDS, "kind")),
    )


def _cycle_and_residual(
    observed_seconds: int, epoch_seconds: int, period_micro_days: int
) -> tuple[int, Fraction]:
    """Nearest cycle and exact O-C residual in seconds."""
    period_seconds = Fraction(period_micro_days * 86_400, 1_000_000)
    elapsed = Fraction(observed_seconds - epoch_seconds)
    cycle = vn.round_half_even_fraction(elapsed / period_seconds)
    return cycle, elapsed - cycle * period_seconds


def eclipse_oc(
    store: Store,
    *,
    target_code: str,
    kind: str = "primary",
    period_days: str | int | None = None,
    period_micro_days: int | None = None,
    epoch_at: str,
) -> dict[str, object]:
    """O-C residuals of timed minima against a stated ephemeris."""
    period = period_bound(period_days, period_micro_days, "period_days")
    epoch = parse_datetime(epoch_at, "epoch_at")
    rows = _events(store, target_code, kind)
    if not rows:
        raise state(
            "insufficient_observations",
            f"target {target_code} has no {kind} eclipse events",
        )
    records: list[Row] = []
    for row in rows:
        observed = parse_datetime(str(row["observed_at"]), "observed_at")
        cycle, residual = _cycle_and_residual(_seconds(observed), _seconds(epoch), period)
        records.append(
            {
                "event_id": row["id"],
                "observed_at": row["observed_at"],
                "cycle": cycle,
                "oc_seconds": vn.round_half_even_fraction(residual),
                "oc_exact_seconds": f"{residual.numerator}/{residual.denominator}",
                "uncertainty_seconds": row["uncertainty_seconds"],
            }
        )
    return {
        "target_code": target_code,
        "kind": kind,
        "period_micro_days": period,
        "period_days": vn.format_micro(period),
        "epoch_at": format_datetime(epoch),
        "records": records,
        "total": len(records),
    }


def eclipse_refine(
    store: Store,
    *,
    target_code: str,
    epoch_at: str,
    kind: str = "primary",
    period_days: str | int | None = None,
    period_micro_days: int | None = None,
) -> dict[str, object]:
    """Suggest a refined ephemeris from timed minima, exact Fraction fit.

    Cycles are assigned from the stated ephemeris, then the
    shared exact line over (cycle, observed seconds) gives the
    suggested period and epoch with residual RMS. Nothing is
    stored: adopting the suggestion is the operator's act.
    """
    period = period_bound(period_days, period_micro_days, "period_days")
    epoch = parse_datetime(epoch_at, "epoch_at")
    rows = _events(store, target_code, kind)
    points: list[tuple[int, int]] = []
    for row in rows:
        observed = parse_datetime(str(row["observed_at"]), "observed_at")
        cycle, _residual = _cycle_and_residual(_seconds(observed), _seconds(epoch), period)
        points.append((cycle, _seconds(observed)))
    if len(points) < 2 or len({cycle for cycle, _s in points}) < 2:
        raise state(
            "insufficient_observations",
            "eclipse refinement needs minima at two or more distinct cycles; "
            f"{target_code} has {len(points)} {kind} events",
        )
    fit = fit_line(points)
    suggested_period_micro = vn.round_half_even_fraction(fit.slope * 1_000_000 / 86_400)
    suggested_epoch = _EPOCH + timedelta(seconds=vn.round_half_even_fraction(fit.intercept))
    return {
        "target_code": target_code,
        "kind": kind,
        "observation_count": len(points),
        "cycle_span": max(cycle for cycle, _s in points) - min(cycle for cycle, _s in points),
        "current_period_micro_days": period,
        "current_epoch_at": format_datetime(epoch),
        "suggested_period_micro_days": suggested_period_micro,
        "suggested_period_days": vn.format_micro(suggested_period_micro),
        "suggested_epoch_at": format_datetime(suggested_epoch),
        "rms_seconds": round(fit.rms),
        "exact_fit": len(points) == 2,
        "method": "unweighted least squares over timed minima, exact Fraction",
    }
