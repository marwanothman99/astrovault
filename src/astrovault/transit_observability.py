"""Observable transits at a site: darkness and altitude coverage.

A predicted window is observable to the extent that three intervals
overlap: the transit itself (ingress to egress), astronomical
darkness at the site (Sun below -18 degrees, the planning-grade
solar model in ``astro_bodies``), and the target above a declared
altitude limit (the same culmination geometry as the nightly
visibility report). Coverage is that overlap in floored basis
points of the full duration, so a transit half lost to dawn reads
5000 bps, never a rounded-up 5001. Windows are ranked by coverage,
then by centre; a scan cap keeps a short-period candidate over a
long range a partial answer instead of an unbounded computation.

Coverage is floored basis points of the full duration, and the
ranking is coverage first, centre second: a fully covered
transit next week outranks a half-covered one tonight, because
the list answers "which windows are worth booking" rather than
"what happens soonest" — the priority report makes the other
trade-off explicitly. The altitude limit defaults to the
network's 20 degrees; raising it is how a site with a high
horizon or a bright horizon sky expresses its real limit, and
the payload echoes the limit used. Darkness is astronomical
(-18 degrees) regardless of the altitude limit, matching the
visibility report, so the two tools never disagree about when
night is. Reasons are reported only for zero-coverage windows
in the unfiltered list, naming each failing condition, so an
operator can tell a daylight transit from a below-horizon one
without recomputing geometry. A decommissioned site is refused
rather than ranked, while a site in maintenance still answers:
geometry does not care about the maintenance schedule, and
planning next month's windows during this month's shutdown is
legitimate. The scan cap counts judged windows, not returned
ones, and truncation is reported with both totals.

The twilight fast path deserves its proof in one place: solar
altitude changes at most about 15 degrees per hour (the
hour-angle rate), so between half-hourly samples it cannot
move more than about 7.5 degrees, and cannot dip below -18
and return if every sample sits above -14, nor rise above
-18 if every sample sits below -22. Windows straddling those
bands take the exact scan-and-bisect path. The margin is
conservative — the true maximum rate is slightly under 15
degrees per hour at the latitudes involved — and the tests
pin a partial-coverage window whose coverage comes from the
exact path, so a fast-path bug that changed borderline
answers would fail against hand-computed overlap.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from astrovault import astro, astro_bodies, visibility
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_exoplanets as vx
from astrovault.errors import refuse, state
from astrovault.registry_list import page_bounds
from astrovault.store import Row, Store
from astrovault.transit_ephemeris import (
    cycles_between,
    date_range_micro_days,
    datetime_to_micro_days,
    window_datetimes,
    window_record,
)
from astrovault.validation_dates import parse_date_window, utc_now

Interval = tuple[datetime, datetime]


def _above_intervals(
    site: Row, target: Row, ingress: datetime, egress: datetime, min_altitude_deg: float
) -> list[Interval]:
    """Spans inside [ingress, egress] with the target above the limit."""
    latitude, longitude = float(site["latitude_deg"]), float(site["longitude_deg"])
    ra, dec = float(target["ra_deg"]), float(target["dec_deg"])
    if astro.transit_altitude_degrees(latitude, dec) < min_altitude_deg:
        return []
    half_span = visibility.above_limit_half_span_hours(latitude, dec, min_altitude_deg)
    if half_span is None:  # circumpolar above the limit
        return [(ingress, egress)]
    span = timedelta(hours=half_span)
    sidereal_day = timedelta(days=astro.SIDEREAL_DAY_SOLAR_DAYS)
    culmination = visibility.transit_time(ingress - sidereal_day, longitude, ra)
    above: list[Interval] = []
    while culmination - span <= egress:
        low, high = max(ingress, culmination - span), min(egress, culmination + span)
        if high > low:
            above.append((low, high))
        culmination += sidereal_day
    return above


def _dark_spans(
    latitude: float, longitude: float, ingress: datetime, egress: datetime
) -> list[Interval]:
    """Astronomical-dark spans inside a transit window.

    Fast path with a proof bound: solar altitude changes at most
    about 15 degrees per hour, so samples every half hour that all
    sit below -22 degrees guarantee darkness throughout (the Sun
    cannot climb 4 degrees and return between samples), and samples
    all above -14 guarantee light. Anything nearer the twilight
    boundary falls through to the exact scan-and-bisect intervals.
    Short-period candidates scanned by the thousand stay cheap;
    borderline windows keep exact coverage.
    """
    duration_minutes = (egress - ingress).total_seconds() / 60.0
    if duration_minutes <= 240:
        steps = max(1, int(duration_minutes // 30))
        altitudes = [
            astro_bodies.solar_altitude_degrees(
                ingress + (egress - ingress) * index / steps, latitude, longitude
            )
            for index in range(steps + 1)
        ]
        if max(altitudes) < -22.0:
            return [(ingress, egress)]
        if min(altitudes) > -14.0:
            return []
    return astro_bodies.dark_intervals(latitude, longitude, ingress, egress, 18.0)


def transit_coverage(
    candidate: Row, target: Row, site: Row, cycle: int, min_altitude_deg: float
) -> Row:
    """One window with its observable coverage at ``site``."""
    ingress, centre, egress = window_datetimes(candidate, cycle)
    latitude, longitude = float(site["latitude_deg"]), float(site["longitude_deg"])
    dark = _dark_spans(latitude, longitude, ingress, egress)
    above = _above_intervals(site, target, ingress, egress, min_altitude_deg)
    pieces = visibility.intersect_intervals(
        visibility.intersect_intervals([(ingress, egress)], dark), above
    )
    observable_seconds = sum((high - low).total_seconds() for low, high in pieces)
    duration_seconds = int(candidate["duration_minutes"]) * 60
    coverage_bps = min(10_000, int(observable_seconds * 10_000 // duration_seconds))
    altitude, _azimuth = astro.altaz(
        moment=centre,
        latitude_deg=latitude,
        longitude_deg=longitude,
        ra_deg=float(target["ra_deg"]),
        dec_deg=float(target["dec_deg"]),
    )
    reasons: list[str] = []
    if coverage_bps == 0:
        if visibility.overlap_seconds([(ingress, egress)], dark) <= 0:
            reasons.append("not_dark_during_transit")
        if visibility.overlap_seconds([(ingress, egress)], above) <= 0:
            reasons.append("below_altitude_limit")
    record = window_record(candidate, cycle)
    record.update(
        {
            "site_code": site["code"],
            "coverage_bps": coverage_bps,
            "observable": coverage_bps > 0,
            "observable_milli_minutes": round(observable_seconds * 1000 / 60),
            "altitude_at_centre_deg": astro.rounded(altitude),
            "sun_altitude_at_centre_deg": astro.rounded(
                astro_bodies.solar_altitude_degrees(centre, latitude, longitude)
            ),
            "reasons": reasons,
        }
    )
    return record


def require_site(store: Store, site_code: str) -> Row:
    """Fetch a site for observability work; decommissioned is refused.

    Shared by the observable report and the priority ranking so
    both apply the same site policy; a ranking that happily
    scheduled a decommissioned site while the observable report
    refused it would be worse than either policy alone.

    Maintenance sites still answer, because planning windows
    beyond a shutdown is legitimate; a decommissioned site
    will never observe again and ranking its windows would be
    planning fiction.
    """
    site = store.fetch("sites", vt.require_code(site_code, "site_code"), "site")
    if site["status"] == "decommissioned":
        raise state("site_decommissioned", f"site {site_code} is decommissioned")
    return site


def observable_transits(
    store: Store,
    code: str,
    *,
    site_code: str,
    from_date: str,
    to_date: str,
    min_altitude_deg: float = vx.DEFAULT_MIN_ALTITUDE_DEG,
    min_coverage_bps: int = vx.DEFAULT_MIN_COVERAGE_BPS,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Ranked observable windows in a date range at one site.

    Only windows reaching ``min_coverage_bps`` are listed; the
    payload still counts every predicted centre in the range. When
    the range holds more centres than the scan cap, the earliest
    cap-worth are judged and the answer is partial (``truncated``).
    """
    candidate = store.fetch("planet_candidates", vt.require_code(code), "candidate")
    target = store.fetch("targets", str(candidate["target_code"]), "target")
    site = require_site(store, site_code)
    altitude_limit = vn.require_float(
        min_altitude_deg, "min_altitude_deg", minimum=0.0, maximum=90.0
    )
    coverage_floor = vn.require_int(min_coverage_bps, "min_coverage_bps", minimum=0, maximum=10_000)
    starts, ends = parse_date_window(
        from_date, to_date, start_field="from_date", end_field="to_date"
    )
    if (ends - starts).days + 1 > vx.MAX_OBSERVABLE_RANGE_DAYS:
        raise refuse(
            "range_too_large",
            f"observability range may span at most {vx.MAX_OBSERVABLE_RANGE_DAYS} days",
        )
    limit, offset = page_bounds(limit, offset)
    start_micro, end_micro = date_range_micro_days(starts, ends)
    first, last = cycles_between(candidate, start_micro, end_micro)
    predicted = max(0, last - first + 1)
    scanned_last = min(last, first + vx.MAX_OBSERVABLE_SCAN - 1)
    judged = [
        transit_coverage(candidate, target, site, cycle, altitude_limit)
        for cycle in range(first, scanned_last + 1)
    ]
    ranked = sorted(
        (row for row in judged if int(row["coverage_bps"]) >= coverage_floor),
        key=lambda row: (-int(row["coverage_bps"]), int(row["centre_micro_days"])),
    )
    truncated = predicted > len(judged)
    return {
        "ok": not truncated,
        "candidate_code": candidate["code"],
        "target_code": target["code"],
        "site_code": site["code"],
        "from_date": starts.isoformat(),
        "to_date": ends.isoformat(),
        "min_altitude_deg": altitude_limit,
        "min_coverage_bps": coverage_floor,
        "predicted_total": predicted,
        "scanned_total": len(judged),
        "records": ranked[offset : offset + limit],
        "total": len(ranked),
        "truncated": truncated,
    }


def upcoming_observable_transits(store: Store, *, days: int = vx.UPCOMING_TRANSIT_DAYS) -> int:
    """Transit centres in the next ``days`` observable from an active site.

    The metrics headline: candidate/confirmed planets only, a centre
    counts once however many sites can see it, and coverage must be
    positive at the default altitude limit. Sites in maintenance
    still count (the geometry does not care); decommissioned sites
    do not. Per-candidate scans honour the same cap as the
    observability report.
    """
    today = utc_now().date()
    start_micro = datetime_to_micro_days(
        datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
    )
    end_micro = start_micro + days * vx.MICRO_DAYS_PER_DAY
    sites = store.query("SELECT * FROM sites WHERE status != 'decommissioned' ORDER BY code")
    if not sites:
        return 0
    candidates = store.query(
        "SELECT * FROM planet_candidates WHERE status IN ('candidate', 'confirmed') "
        "ORDER BY code"
    )
    count = 0
    for candidate in candidates:
        target = store.fetch("targets", str(candidate["target_code"]), "target")
        first, last = cycles_between(candidate, start_micro, end_micro)
        scanned_last = min(last, first + vx.MAX_OBSERVABLE_SCAN - 1)
        for cycle in range(first, scanned_last + 1):
            if any(
                int(
                    transit_coverage(candidate, target, site, cycle, vx.DEFAULT_MIN_ALTITUDE_DEG)[
                        "coverage_bps"
                    ]
                )
                > 0
                for site in sites
            ):
                count += 1
    return count
