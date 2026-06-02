"""Minor-planet position and ephemeris reports.

The mathematics lives in ``minor_planet_orbits``; this
module states its approximations in every payload --
Keplerian propagation, circular 1 AU Earth opposite the
approximate Sun, magnitude ``H + 5*log10(r*delta)`` with no
phase function. A lost object's ephemeris still computes (a
recovery search needs a place to look) but reports
``ok: false``; with a site named, an ephemeris with no row
observable in darkness above the altitude limit is likewise
partial. Observable judgement reuses the nightly visibility
report, so minor planets are judged by the same darkness
and altitude geometry as fixed targets.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from astrovault import validation_dates as vd
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import visibility
from astrovault import vocab_minor_planets as vm
from astrovault.astro_bodies import format_instant
from astrovault.coordinates import (
    format_dec_microarcsec,
    format_degrees_microarcsec,
    format_ra_microarcsec,
)
from astrovault.errors import refuse
from astrovault.minor_planet_orbits import (
    find_alignments,
    geocentric_position,
    heliocentric_position,
)
from astrovault.minor_planets import elements_of
from astrovault.store import Row, Store

_ACCURACY = (
    "Keplerian elements as stored; circular 1 AU Earth opposite the "
    "approximate Sun; no perturbations, light-time, or aberration; "
    "magnitude H + 5*log10(r*delta) with no phase function"
)


def _position_payload(row: Row, moment: datetime) -> dict[str, object]:
    elements = elements_of(row)
    position = geocentric_position(elements, moment)
    heliocentric = heliocentric_position(elements, moment)
    ra_uas = round(position.ra_deg * 3_600_000_000)
    dec_uas = round(position.dec_deg * 3_600_000_000)
    return {
        "at": format_instant(moment),
        "ra_microarcsec": ra_uas,
        "dec_microarcsec": dec_uas,
        "ra_deg": format_degrees_microarcsec(ra_uas),
        "dec_deg": format_degrees_microarcsec(dec_uas),
        "ra_sexagesimal": format_ra_microarcsec(ra_uas),
        "dec_sexagesimal": format_dec_microarcsec(dec_uas),
        "distance_milli_au": round(position.distance_au * 1000),
        "heliocentric_distance_milli_au": round(position.heliocentric_distance_au * 1000),
        "elongation_milli_deg": round(position.elongation_deg * 1000),
        "phase_angle_milli_deg": round(position.phase_angle_deg * 1000),
        "magnitude_milli": position.magnitude_milli,
        "magnitude": vn.format_milli(position.magnitude_milli),
        "motion_milli_arcsec_per_hour": position.motion_milli_arcsec_per_hour,
        "ra_rate_milli_arcsec_per_hour": position.ra_rate_milli_arcsec_per_hour,
        "dec_rate_milli_arcsec_per_hour": position.dec_rate_milli_arcsec_per_hour,
        "true_anomaly_milli_deg": round(heliocentric.true_anomaly_deg * 1000),
        "mean_anomaly_milli_deg": round(heliocentric.mean_anomaly_deg * 1000),
    }


def _planet_head(row: Row) -> dict[str, object]:
    return {
        "minor_planet": row["code"],
        "designation": row["designation"],
        "name": row["name"],
        "status": row["status"],
        "accuracy": _ACCURACY,
    }


def minor_planet_position(
    store: Store, *, code: str, at: str, site_code: str | None = None
) -> dict[str, object]:
    """Geocentric position at one instant, optionally judged at a site."""
    row = store.fetch("minor_planets", vt.require_code(code), "minor_planet")
    moment = vd.parse_datetime(at, "at")
    payload = _planet_head(row)
    payload.update(_position_payload(row, moment))
    warnings = ["lost_object"] if row["status"] == "lost" else []
    if site_code is not None:
        site = store.fetch("sites", vt.require_code(site_code, "site_code"), "site")
        position = geocentric_position(elements_of(row), moment)
        payload["site"] = {
            "site": site["code"],
            **visibility.evaluate_instant(
                latitude_deg=float(site["latitude_deg"]),
                longitude_deg=float(site["longitude_deg"]),
                ra_deg=position.ra_deg,
                dec_deg=position.dec_deg,
                moment=moment,
                constraints=visibility.ObservingConstraints(),
            ),
        }
    payload["warnings"] = warnings
    payload["ok"] = not warnings
    return payload


def minor_planet_ephemeris(
    store: Store,
    *,
    code: str,
    from_date: str,
    to_date: str,
    step_days: int | None = None,
    site_code: str | None = None,
    min_altitude_deg: str | int | None = None,
) -> dict[str, object]:
    """Positions over a date range, alignments, and site observability."""
    row = store.fetch("minor_planets", vt.require_code(code), "minor_planet")
    starts, ends = vd.parse_date_window(
        from_date, to_date, start_field="from_date", end_field="to_date"
    )
    step = vn.require_int(
        1 if step_days is None else step_days, "step_days", minimum=1, maximum=366
    )
    span_days = (ends - starts).days
    if span_days > vm.MAX_EPHEMERIS_SPAN_DAYS:
        raise refuse(
            "ephemeris_span_too_long",
            f"ephemeris spans at most {vm.MAX_EPHEMERIS_SPAN_DAYS} days: {span_days}",
        )
    row_count = span_days // step + 1
    if row_count > vm.MAX_EPHEMERIS_ROWS:
        raise refuse(
            "ephemeris_too_many_rows",
            f"ephemeris states at most {vm.MAX_EPHEMERIS_ROWS} rows; "
            f"{row_count} requested, widen --step-days",
        )
    site = None
    if site_code is not None:
        site = store.fetch("sites", vt.require_code(site_code, "site_code"), "site")
    altitude_limit = 20.0
    if min_altitude_deg is not None:
        altitude_limit = vn.require_float(
            float(vn.parse_decimal_milli(min_altitude_deg, "min_altitude_deg")) / 1000.0,
            "min_altitude_deg",
            minimum=0.0,
            maximum=90.0,
        )
    rows: list[dict[str, object]] = []
    observable_rows = 0
    current: date = starts
    while current <= ends:
        moment = datetime.combine(current, time(0, 0), tzinfo=timezone.utc)
        entry = _position_payload(row, moment)
        entry["date"] = current.isoformat()
        if site is not None:
            position = geocentric_position(elements_of(row), moment)
            report = visibility.visibility_report(
                latitude_deg=float(site["latitude_deg"]),
                longitude_deg=float(site["longitude_deg"]),
                ra_deg=position.ra_deg,
                dec_deg=position.dec_deg,
                on_date=current,
                min_altitude_deg=altitude_limit,
            )
            entry["observable"] = report["observable"]
            entry["visible_minutes"] = report["visible_minutes"]
            entry["transit_at"] = report["transit_at"]
            entry["transit_altitude_deg"] = report["transit_altitude_deg"]
            if report["observable"]:
                observable_rows += 1
        rows.append(entry)
        current += timedelta(days=step)
    start_moment = datetime.combine(starts, time(0, 0), tzinfo=timezone.utc)
    end_moment = datetime.combine(ends + timedelta(days=1), time(0, 0), tzinfo=timezone.utc)
    warnings = ["lost_object"] if row["status"] == "lost" else []
    if site is not None and observable_rows == 0:
        warnings.append("not_observable_from_site")
    payload = _planet_head(row)
    payload.update(
        {
            "from_date": starts.isoformat(),
            "to_date": ends.isoformat(),
            "step_days": step,
            "site": site["code"] if site is not None else None,
            "min_altitude_deg": altitude_limit if site is not None else None,
            "observable_rows": observable_rows if site is not None else None,
            "rows": rows,
            "alignments": find_alignments(elements_of(row), start_moment, end_moment),
            "warnings": warnings,
            "ok": not warnings,
        }
    )
    return payload
