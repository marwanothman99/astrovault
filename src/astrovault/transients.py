"""Transient events and their deterministic priority score.

An event is a discovered sky transient from a declared source
vocabulary, positioned in exact integer micro-arcseconds, with an
optional magnitude (integer milli-magnitudes; unknown is ``None``,
never a sentinel) and a localisation uncertainty in integer tenths of
an arcminute. Classification starts ``unclassified`` and is set
explicitly; the lifecycle is new -> triaged -> following -> closed
(rejected from new/triaged).

Priority score (0..1000, higher is more urgent) is computed, never
stored, from three documented integer components so it ages honestly
and is reproducible for any ``as_of`` instant:

- magnitude (0..500): ``clamp((25000 - magnitude_milli) // 50, 0, 500)``
  — magnitude 0 scores 500, 15 scores 200, 25+ scores 0; an unknown
  magnitude scores a neutral 100.
- uncertainty (0..300): ``clamp(300 - uncertainty_arcmin_tenths, 0, 300)``
  — a pinpoint scores 300, 10 arcmin scores 200, 30+ arcmin scores 0.
- age (0..200): ``clamp(200 - age_hours, 0, 200)`` where ``age_hours``
  is whole hours from discovery to ``as_of`` (clamped at 0 for a
  future-dated discovery) — fresh scores 200, decaying one point per
  hour to 0 after 200 hours.

Example: magnitude 15, uncertainty 5.0 arcmin, age 10 hours scores
200 + 250 + 190 = 640.
"""

from __future__ import annotations

from datetime import datetime

from astrovault import registry_common as rc
from astrovault.coordinates import SkyPosition, enrich_sky_position, resolve_sky_position
from astrovault.declarations_engineering import (
    TRANSIENT_CLASSIFICATIONS,
    TRANSIENT_SOURCES,
    TRANSIENT_STATUSES,
    TRANSIENT_TRANSITIONS,
)
from astrovault.errors import state
from astrovault.registry_shapes import inserter, lister, status_setter
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    format_datetime,
    parse_datetime,
    utc_now,
)
from astrovault.validation_numbers import (
    format_milli,
    format_tenths,
    parse_decimal_milli,
    parse_decimal_tenths,
    parse_exact_bounded,
)
from astrovault.validation_text import (
    optional_text,
    require_actor_code,
    require_choice,
    require_code,
)

MAX_UNCERTAINTY_ARCMIN_TENTHS = 108_000
UNKNOWN_MAGNITUDE_POINTS = 100


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def priority_components(
    *, magnitude_milli: int | None, uncertainty_arcmin_tenths: int, age_minutes: int
) -> dict[str, int]:
    """The three documented score components and their total."""
    magnitude_points = (
        UNKNOWN_MAGNITUDE_POINTS
        if magnitude_milli is None
        else _clamp((25_000 - magnitude_milli) // 50, 0, 500)
    )
    uncertainty_points = _clamp(300 - uncertainty_arcmin_tenths, 0, 300)
    age_points = _clamp(200 - max(age_minutes, 0) // 60, 0, 200)
    return {
        "magnitude_points": magnitude_points,
        "uncertainty_points": uncertainty_points,
        "age_points": age_points,
        "priority_score": magnitude_points + uncertainty_points + age_points,
    }


def _as_of_moment(as_of: str | None) -> datetime:
    if as_of is None:
        return utc_now().replace(microsecond=0)
    return parse_datetime(as_of, "as_of")


def enrich_event(row: Row, as_of: datetime) -> Row:
    enrich_sky_position(row)
    discovered = parse_datetime(str(row["discovered_at"]), "discovered_at")
    age_minutes = int((as_of - discovered).total_seconds()) // 60
    row["magnitude"] = (
        format_milli(int(row["magnitude_milli"])) if row["magnitude_milli"] is not None else None
    )
    row["uncertainty_arcmin"] = format_tenths(int(row["uncertainty_arcmin_tenths"]))
    row["age_minutes"] = age_minutes
    row["score_as_of"] = format_datetime(as_of)
    row.update(
        priority_components(
            magnitude_milli=row["magnitude_milli"],
            uncertainty_arcmin_tenths=int(row["uncertainty_arcmin_tenths"]),
            age_minutes=age_minutes,
        )
    )
    return row


_insert = inserter("transient_events", "transient_event")


def create_transient(
    store: Store,
    *,
    actor: str,
    code: str,
    source: str,
    discovered_at: str,
    position: SkyPosition,
    magnitude: str | int | None = None,
    magnitude_milli: int | None = None,
    uncertainty_arcmin: str | int | None = None,
    uncertainty_arcmin_tenths: int | None = None,
    classification: str = "unclassified",
    notes: str = "",
) -> Row:
    actor, code = require_actor_code(actor, code)
    discovered = parse_datetime(discovered_at, "discovered_at")
    magnitude_value: int | None = None
    if magnitude is not None or magnitude_milli is not None:
        magnitude_value = parse_exact_bounded(
            magnitude,
            magnitude_milli,
            parse_decimal_milli,
            "magnitude",
            minimum=-30_000,
            maximum=40_000,
        )
    values = rc.coded_values(
        code,
        status="new",
        source=require_choice(source, TRANSIENT_SOURCES, "source"),
        discovered_at=format_datetime(discovered),
        **resolve_sky_position(position),
        magnitude_milli=magnitude_value,
        uncertainty_arcmin_tenths=parse_exact_bounded(
            uncertainty_arcmin,
            uncertainty_arcmin_tenths,
            parse_decimal_tenths,
            "uncertainty_arcmin",
            minimum=0,
            maximum=MAX_UNCERTAINTY_ARCMIN_TENTHS,
            default=0,
        ),
        classification=require_choice(classification, TRANSIENT_CLASSIFICATIONS, "classification"),
        notes=optional_text(notes, "notes"),
    )
    with store.transaction():
        row = _insert(
            store,
            values,
            actor,
            source=values["source"],
            classification=values["classification"],
        )
        return enrich_event(row, discovered)


def get_transient(store: Store, code: str, *, as_of: str | None = None) -> Row:
    row = store.fetch("transient_events", require_code(code), "transient_event")
    return enrich_event(row, _as_of_moment(as_of))


def list_transients(
    store: Store,
    page: rc.Page | None = None,
    *,
    as_of: str | None = None,
    **given: object,
) -> tuple[list[Row], int]:
    """Paged events with scores computed at one shared ``as_of``."""
    moment = _as_of_moment(as_of)
    lister_fn = lister(
        "transient_events",
        TRANSIENT_STATUSES,
        ("code", "notes"),
        filters=(("source", TRANSIENT_SOURCES), ("classification", TRANSIENT_CLASSIFICATIONS)),
    )
    rows, total = lister_fn(store, page, **given)
    return [enrich_event(row, moment) for row in rows], total


def _enrich_now(row: Row) -> Row:
    return enrich_event(row, _as_of_moment(None))


set_transient_status = status_setter(
    "transient_events",
    "transient_event",
    TRANSIENT_STATUSES,
    TRANSIENT_TRANSITIONS,
    enrich=_enrich_now,
)


def classify_transient(
    store: Store, *, actor: str, code: str, classification: str, as_of: str | None = None
) -> Row:
    """Set the classification; closed/rejected events are history."""
    actor, code = require_actor_code(actor, code)
    classification = require_choice(classification, TRANSIENT_CLASSIFICATIONS, "classification")
    with store.transaction():
        event = store.fetch("transient_events", code, "transient_event")
        if event["status"] in ("closed", "rejected"):
            raise state(
                "transient_event_closed",
                f"transient event {code} is {event['status']}; it cannot be reclassified",
            )
        if event["classification"] == classification:
            raise state("already_in_state", f"transient event {code} is already {classification}")
        rc.update_row(store, "transient_events", code, classification=classification)
        store.audit_action(
            actor,
            "transient_event.classify",
            code,
            **{"from": event["classification"]},
            to=classification,
        )
        return enrich_event(
            store.fetch("transient_events", code, "transient_event"), _as_of_moment(as_of)
        )


def transient_score(store: Store, code: str, *, as_of: str | None = None) -> dict[str, object]:
    """Score breakdown for one event at ``as_of`` (default now)."""
    event = get_transient(store, code, as_of=as_of)
    return {
        "event_code": event["code"],
        "status": event["status"],
        "source": event["source"],
        "classification": event["classification"],
        "discovered_at": event["discovered_at"],
        "as_of": event["score_as_of"],
        "age_minutes": event["age_minutes"],
        "magnitude_milli": event["magnitude_milli"],
        "uncertainty_arcmin_tenths": event["uncertainty_arcmin_tenths"],
        "magnitude_points": event["magnitude_points"],
        "uncertainty_points": event["uncertainty_points"],
        "age_points": event["age_points"],
        "priority_score": event["priority_score"],
    }
