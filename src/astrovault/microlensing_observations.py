"""Microlensing observations: photometry links, residuals, refit.

An observation links one existing photometry point into one
event's light curve. The point itself is never copied or
edited: condemning it through its quality flag removes it from
analysis here exactly as everywhere else. When the event names
a target, a point of another target is refused -- a light
curve mixing two stars would fit neither. Analysis reads
``good`` points, ``suspect`` only on request, ``rejected``
never, and reports how many linked points each exclusion
removed so a thin fit says why it is thin.

Residuals are exact: predicted magnitudes round to
milli-magnitudes first, residuals are integer differences, and
chi-square is a rational sum over stated uncertainties,
reported in milli-units beside its exact fraction. A point
beyond five stated uncertainties is flagged anomalous, never
removed: in microlensing an anomaly is often the science
(a planet, a binary source), and the report's job is to point
at it, not to clean it away. Refit searches (t0, u0, tE) by
the deterministic grid-plus-refine in ``microlensing_model``
and applies the result only when asked, audited with the
before/after chi-square.
Links, not copies
-----------------
An observation link points at a photometry point; it never
copies the measurement. Correcting or condemning the point
therefore corrects every residuals report that uses it, and
there is no second copy to drift. A point whose target
disagrees with the event's named target is refused at link
time, when the mistake is cheap, rather than discovered as a
wild residual later.

Judging the fit
---------------
Residuals are exact integer differences against the predicted
milli-magnitude, and chi-square is kept as a rational until
the final milli rounding, so the reported figure is the stored
parameters' figure. Five-sigma anomalies are flagged, never
removed: in microlensing an anomaly is often the discovery --
a planet, a binary source -- and deleting it to improve the
fit would be destroying the signal. Refit is a bounded local
search around the stated solution and applies only on request;
the report alone changes nothing.
Refit discipline
----------------
The refit report and the refit application are separate
commands in spirit even when they share a function: reporting
is a read an operator may run freely, applying rewrites the
stated parameters and is audited with the before-and-after
chi-square so the improvement that justified the change stays
attached to it. Too few usable points and too many are both
reported as not-ok rather than raised, because both are
answers about the data in hand, not errors in the request.
Suspect points join the fit only when the operator asks, and
rejected points never do; the exclusion counts in every
report keep that choice visible instead of letting a clean
chi-square imply a clean dataset.
"""

from __future__ import annotations

from fractions import Fraction

from astrovault import validation_dates as vd
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_microlensing as vm
from astrovault.errors import conflict, state
from astrovault.microlensing_events import get_event, params_of
from astrovault.microlensing_model import (
    LightPoint,
    chi2_fraction,
    predicted_magnitude_milli,
    refit,
)
from astrovault.microlensing_time import MODEL_NOTE, datetime_to_mjd
from astrovault.registry_list import paged_rows
from astrovault.registry_write import fetch_by_id, insert_audited_row, update_row
from astrovault.store import Row, Store

_LINK_COLUMNS = (
    "o.id AS id, o.event_code AS event_code, "
    "o.photometry_point_id AS photometry_point_id, o.notes AS notes, "
    "o.created_at AS created_at, o.updated_at AS updated_at, "
    "p.target_code AS target_code, p.observed_at AS observed_at, "
    "p.filter_name AS filter_name, p.magnitude_milli AS magnitude_milli, "
    "p.uncertainty_milli AS uncertainty_milli, "
    "p.instrument_code AS instrument_code, p.quality AS quality"
)
_LINK_FROM = (
    "FROM microlensing_observations o " "JOIN photometry_points p ON p.id = o.photometry_point_id"
)
MAX_REFIT_POINTS = 1_000


def _enrich_link(row: Row) -> Row:
    """Decimal magnitude spellings beside one linked point."""
    row["magnitude"] = vn.format_milli(int(row["magnitude_milli"]))
    row["uncertainty"] = vn.format_milli(int(row["uncertainty_milli"]))
    return row


def link_observation(
    store: Store,
    *,
    actor: str,
    event_code: str,
    photometry_point_id: int,
    notes: str = "",
) -> Row:
    """Link one photometry point into an event's light curve, audited."""
    actor = vt.require_actor(actor)
    event_code = vt.require_code(event_code, "event_code")
    point_id = vn.require_id(photometry_point_id, "photometry_point_id")
    with store.transaction():
        event = store.fetch("microlensing_events", event_code, "microlensing_event")
        point = fetch_by_id(store, "photometry_points", point_id, "photometry_point")
        if event["target_code"] is not None and point["target_code"] != event["target_code"]:
            raise conflict(
                "observation_target_mismatch",
                f"point {point_id} measures {point['target_code']}, "
                f"not event target {event['target_code']}",
            )
        existing = store.query_one(
            "SELECT id FROM microlensing_observations "
            "WHERE event_code = ? AND photometry_point_id = ?",
            (event_code, point_id),
        )
        if existing is not None:
            raise conflict(
                "observation_exists",
                f"point {point_id} already linked to {event_code} (id {existing['id']})",
            )
        row = insert_audited_row(
            store,
            "microlensing_observations",
            {
                "event_code": event_code,
                "photometry_point_id": point_id,
                "notes": vt.optional_text(notes, "notes"),
            },
            actor,
            "microlensing_observation.link",
            event=event_code,
            photometry_point_id=point_id,
        )
        linked = store.query_one(
            f"SELECT {_LINK_COLUMNS} {_LINK_FROM} WHERE o.id = ?", (row["id"],)
        )
        assert linked is not None  # noqa: S101 - just inserted in this transaction
        return _enrich_link(linked)


def unlink_observation(store: Store, *, actor: str, observation_id: int) -> Row:
    """Remove one observation link, audited; the point itself stays."""
    actor = vt.require_actor(actor)
    observation_id = vn.require_id(observation_id, "id")
    with store.transaction():
        row = fetch_by_id(
            store, "microlensing_observations", observation_id, "microlensing_observation"
        )
        store.conn.execute("DELETE FROM microlensing_observations WHERE id = ?", (observation_id,))
        store.audit_action(
            actor,
            "microlensing_observation.unlink",
            str(observation_id),
            event=row["event_code"],
            photometry_point_id=row["photometry_point_id"],
        )
        return row


def list_observations(
    store: Store, event_code: str, *, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    """Paged linked points for one event, oldest observation first."""
    event_code = vt.require_code(event_code, "event_code")
    store.fetch("microlensing_events", event_code, "microlensing_event")
    rows, total = paged_rows(
        store,
        select=_LINK_COLUMNS,
        from_sql=_LINK_FROM,
        where="WHERE o.event_code = :event_code",
        params={"event_code": event_code},
        order_by="p.observed_at, o.id",
        page=(limit, offset),
    )
    return [_enrich_link(row) for row in rows], total


def _usable_points(
    store: Store, event_code: str, *, include_suspect: bool
) -> tuple[list[Row], dict[str, int]]:
    rows = store.query(
        f"SELECT {_LINK_COLUMNS} {_LINK_FROM} WHERE o.event_code = ? ORDER BY p.observed_at, o.id",
        (event_code,),
    )
    if len(rows) > vm.MAX_ANALYSIS_POINTS:
        raise state(
            "too_many_points",
            f"microlensing analysis judges at most {vm.MAX_ANALYSIS_POINTS} points; "
            f"{event_code} has {len(rows)} linked",
        )
    usable = [
        row
        for row in rows
        if row["quality"] == "good" or (include_suspect and row["quality"] == "suspect")
    ]
    excluded = {
        "linked": len(rows),
        "usable": len(usable),
        "excluded_suspect": sum(1 for row in rows if row["quality"] == "suspect")
        if not include_suspect
        else 0,
        "excluded_rejected": sum(1 for row in rows if row["quality"] == "rejected"),
    }
    return usable, excluded


def _light_points(rows: list[Row]) -> list[LightPoint]:
    """Linked rows as model light points on the MJD axis."""
    return [
        LightPoint(
            mjd=datetime_to_mjd(vd.parse_datetime(str(row["observed_at"]), "observed_at")),
            magnitude_milli=int(row["magnitude_milli"]),
            uncertainty_milli=int(row["uncertainty_milli"]),
        )
        for row in rows
    ]


def _chi2_milli(chi2: Fraction) -> int:
    """Exact chi-square rounded half-even to milli-units."""
    return round(chi2 * 1000)


def residuals_report(
    store: Store, code: str, *, include_suspect: bool = False
) -> dict[str, object]:
    """Per-point residuals, exact chi-square, and anomaly flags."""
    event = get_event(store, code)
    params = params_of(event)
    rows, counts = _usable_points(store, code, include_suspect=include_suspect)
    points = _light_points(rows)
    residual_rows: list[dict[str, object]] = []
    anomalies: list[int] = []
    for row, point in zip(rows, points, strict=True):
        predicted = predicted_magnitude_milli(params, point.mjd)
        residual = point.magnitude_milli - predicted
        anomaly = residual * residual > vm.ANOMALY_SIGMA**2 * point.uncertainty_milli**2
        if anomaly:
            anomalies.append(int(row["photometry_point_id"]))
        residual_rows.append(
            {
                "observation_id": row["id"],
                "photometry_point_id": row["photometry_point_id"],
                "observed_at": row["observed_at"],
                "filter_name": row["filter_name"],
                "quality": row["quality"],
                "observed_magnitude_milli": point.magnitude_milli,
                "predicted_magnitude_milli": predicted,
                "residual_milli": residual,
                "uncertainty_milli": point.uncertainty_milli,
                "sigma_milli": round(abs(residual) * 1000 / point.uncertainty_milli),
                "anomaly": anomaly,
            }
        )
    chi2 = chi2_fraction(params, points)
    dof = len(points) - 3
    return {
        "ok": bool(points) and not anomalies,
        "event_code": code,
        "status": event["status"],
        **counts,
        "chi2_milli": _chi2_milli(chi2),
        "chi2_fraction": f"{chi2.numerator}/{chi2.denominator}",
        "degrees_of_freedom": dof,
        "reduced_chi2_milli": _chi2_milli(chi2 / dof) if dof > 0 else None,
        "anomaly_sigma": vm.ANOMALY_SIGMA,
        "anomalous_point_ids": anomalies,
        "rows": residual_rows,
        "model": MODEL_NOTE,
    }


def refit_event(
    store: Store,
    *,
    actor: str,
    code: str,
    include_suspect: bool = False,
    apply: bool = False,
) -> dict[str, object]:
    """Refit (t0, u0, tE) against linked points; apply only when asked."""
    actor = vt.require_actor(actor)
    event = get_event(store, code)
    params = params_of(event)
    rows, counts = _usable_points(store, code, include_suspect=include_suspect)
    base: dict[str, object] = {
        "event_code": code,
        "status": event["status"],
        **counts,
        "applied": False,
        "model": MODEL_NOTE,
        "search": "coarse grid (t0 offsets, u0/tE multipliers) plus "
        "coordinate-descent refinement; source magnitude and blend fixed",
    }
    if len(rows) < vm.MIN_REFIT_POINTS:
        return {
            **base,
            "ok": False,
            "reason": "insufficient_points",
            "minimum_points": vm.MIN_REFIT_POINTS,
        }
    if len(rows) > MAX_REFIT_POINTS:
        return {
            **base,
            "ok": False,
            "reason": "too_many_points",
            "maximum_points": MAX_REFIT_POINTS,
        }
    result = refit(params, _light_points(rows))
    fitted = result.params
    payload: dict[str, object] = {
        **base,
        "ok": True,
        "reason": None,
        "evaluations": result.evaluations,
        "chi2_before_milli": _chi2_milli(result.chi2_before),
        "chi2_after_milli": _chi2_milli(result.chi2_after),
        "t0_micro_day": fitted.t0_micro_day,
        "t0_mjd": vn.format_micro(fitted.t0_micro_day),
        "u0_micro": fitted.u0_micro,
        "u0": vn.format_micro(fitted.u0_micro),
        "te_milli_days": fitted.te_milli_days,
        "te_days": vn.format_milli(fitted.te_milli_days),
    }
    if apply:
        with store.transaction():
            store.fetch("microlensing_events", code, "microlensing_event")
            update_row(
                store,
                "microlensing_events",
                code,
                t0_micro_day=fitted.t0_micro_day,
                u0_micro=fitted.u0_micro,
                te_milli_days=fitted.te_milli_days,
            )
            store.audit_action(
                actor,
                "microlensing_event.refit",
                code,
                chi2_before_milli=payload["chi2_before_milli"],
                chi2_after_milli=payload["chi2_after_milli"],
                points=len(rows),
            )
        payload["applied"] = True
    return payload
