"""Microlensing follow-up prioritisation and ToO promotion.

Priority score (0..1000, higher is more urgent) is computed,
never stored, from three documented integer components at a
stated instant, mirroring the transient score's shape so the
two queues read alike:

- peak brightness (0..500): ``clamp((25000 - peak_milli)//50,
  0, 500)`` -- a peak at magnitude 15 scores 200.
- peak urgency (0..300): before peak, ``clamp(300 -
  days_to_peak*10, 0, 300)`` so tonight's peak scores near
  300 and one a month out scores 0; after peak the same decay
  runs from the peak, because a fading event still repays
  prompt coverage of its tail.
- current magnification (0..200):
  ``clamp(round(100*log10(A_now)), 0, 200)`` -- A=10 scores
  100, A=100 scores 200.

Only ``ongoing`` and ``peak-passed`` events rank; completed
and false-alarm events are counted as excluded, not silently
dropped from the report. Promotion to follow-up reuses the
existing transient/follow-up machinery: an event without a
linked transient creates one at its predicted magnitude, then
the ordinary follow-up request (segregated approval, expiry,
allocation accounting) carries the rest. There is no parallel
microlensing scheduling path to drift from the ToO rules.
A ranking an operator can argue with
-----------------------------------
The score is three declared components -- peak brightness,
urgency around the peak, and current magnification -- each
clamped to its own band, so no single term can dominate the
list and every rank can be explained from the printed
components. It is computed at read time from the stated
parameters, never stored, because a stored score would go
stale silently as the peak approaches. Only live events rank;
completed and false-alarm events are counted as excluded so
the operator can see the ranking is not hiding them.

Promotion reuses the ordinary machinery
--------------------------------------
Asking for follow-up creates the same ToO request any
transient gets, with the same segregated approval, rather than
a microlensing-shaped side channel. The event gains a linked
transient if it had none, so the request, the transient, and
the event stay one story across three tables.
Expiry and timing are the operator's, stated explicitly. The
promotion instant defaults to now at minute precision, matching
how follow-up requests elsewhere are stamped, but a rehearsal
or a backfill can state it, and the predicted magnitude on a
freshly created transient is the model's magnitude at that
instant rather than the peak -- the transient record should
describe the event as found, not as it will be at its best.
A closed event refuses promotion outright: completed and
false-alarm events asking for telescope time is exactly the
waste the lifecycle exists to prevent, and reopening one is a
status decision an operator makes visibly, not a side effect
of a follow-up request.
"""

from __future__ import annotations

import math
from typing import cast

from astrovault import followups, transients
from astrovault import validation_dates as vd
from astrovault import validation_text as vt
from astrovault.coordinates import SkyPosition
from astrovault.errors import state
from astrovault.microlensing_events import enrich_event, get_event, params_of
from astrovault.microlensing_model import (
    MicrolensingParams,
    magnification,
    peak_magnitude_milli,
    predicted_magnitude_milli,
    separation_u,
)
from astrovault.microlensing_time import MODEL_NOTE, datetime_to_mjd, mjd_to_datetime_text
from astrovault.registry_list import page_bounds
from astrovault.registry_write import update_row
from astrovault.store import Row, Store


def _clamp(value: int, low: int, high: int) -> int:
    """One score component held inside its declared band."""
    return max(low, min(high, value))


def priority_components(params: MicrolensingParams, as_of_mjd: float) -> dict[str, int]:
    """The three documented score components and their total."""
    peak_milli = peak_magnitude_milli(params)
    brightness = _clamp((25_000 - peak_milli) // 50, 0, 500)
    days_from_peak = abs(as_of_mjd - params.t0_mjd)
    urgency = _clamp(300 - round(days_from_peak * 10), 0, 300)
    current_a = magnification(separation_u(params, as_of_mjd))
    magnification_points = _clamp(round(100 * math.log10(current_a)), 0, 200)
    return {
        "brightness_points": brightness,
        "urgency_points": urgency,
        "magnification_points": magnification_points,
        "priority_score": brightness + urgency + magnification_points,
    }


def priority_report(
    store: Store, *, as_of: str | None = None, limit: int = 100, offset: int = 0
) -> dict[str, object]:
    """Ranked ongoing/peak-passed events at one shared instant."""
    moment = vd.parse_datetime(as_of, "as_of") if as_of else vd.utc_now().replace(microsecond=0)
    as_of_mjd = datetime_to_mjd(moment)
    rows = store.query(
        "SELECT * FROM microlensing_events WHERE status IN ('ongoing', 'peak-passed') "
        "ORDER BY t0_micro_day, code"
    )
    excluded = store.query_one(
        "SELECT COUNT(*) AS n FROM microlensing_events "
        "WHERE status IN ('completed', 'false-alarm')"
    )
    ranked: list[dict[str, object]] = []
    for row in rows:
        params = params_of(row)
        enriched = enrich_event(dict(row))
        ranked.append(
            {
                "event_code": row["code"],
                "status": row["status"],
                "target_code": row["target_code"],
                "transient_code": row["transient_code"],
                "peak_at": enriched["t0_at"],
                "days_from_peak_milli": round((as_of_mjd - params.t0_mjd) * 1000),
                "peak_magnitude_milli": enriched["peak_magnitude_milli"],
                "predicted_magnitude_milli": predicted_magnitude_milli(params, as_of_mjd),
                **priority_components(params, as_of_mjd),
            }
        )
    ranked.sort(key=lambda item: (-cast(int, item["priority_score"]), str(item["event_code"])))
    limit, offset = page_bounds(limit, offset)
    return {
        "ok": True,
        "as_of": mjd_to_datetime_text(as_of_mjd),
        "ranked": len(ranked),
        "excluded_completed_or_false_alarm": int(excluded["n"]) if excluded else 0,
        "rows": ranked[offset : offset + limit],
        "total": len(ranked),
        "model": MODEL_NOTE,
    }


def promote_to_followup(
    store: Store,
    *,
    actor: str,
    code: str,
    followup_code: str,
    telescope_code: str,
    requested_minutes: int,
    expires_at: str,
    transient_code: str | None = None,
    instrument_code: str | None = None,
    proposal_code: str | None = None,
    allocation_id: int | None = None,
    at: str | None = None,
    notes: str = "",
) -> Row:
    """Create a ToO follow-up request for one live event, transactionally.

    A linked transient is reused; otherwise one is created at
    the event's predicted magnitude for the stated instant
    (default now) and linked back to the event, so the packet,
    transient, event, and request provenance chain stays whole.
    Completed and false-alarm events take no follow-up.
    """
    actor, code = vt.require_actor_code(actor, code)
    followup_code = vt.require_code(followup_code, "followup_code")
    transient_code = vt.optional_code(transient_code, "transient_code")
    moment = vd.parse_datetime(at, "at") if at else vd.utc_now().replace(second=0, microsecond=0)
    with store.transaction():
        event = get_event(store, code)
        if event["status"] in ("completed", "false-alarm"):
            raise state(
                "microlensing_event_closed",
                f"microlensing event {code} is {event['status']}; it takes no follow-up",
            )
        linked = event["transient_code"]
        if linked is not None and transient_code not in (None, linked):
            raise state(
                "microlensing_transient_mismatch",
                f"microlensing event {code} already links transient {linked}",
            )
        if linked is None:
            linked = transient_code or f"{code[:56]}-tr"
            params = params_of(event)
            if store.exists("transient_events", str(linked)):
                update_row(store, "microlensing_events", code, transient_code=linked)
            else:
                transients.create_transient(
                    store,
                    actor=actor,
                    code=str(linked),
                    source="other",
                    discovered_at=vd.format_datetime(moment),
                    position=SkyPosition(
                        ra_microarcsec=int(event["ra_microarcsec"]),
                        dec_microarcsec=int(event["dec_microarcsec"]),
                    ),
                    magnitude_milli=predicted_magnitude_milli(params, datetime_to_mjd(moment)),
                    classification="other",
                    notes=f"microlensing event {code} promoted to follow-up",
                )
                update_row(store, "microlensing_events", code, transient_code=linked)
        request = followups.create_followup(
            store,
            actor=actor,
            code=followup_code,
            event_code=str(linked),
            telescope_code=telescope_code,
            requested_minutes=requested_minutes,
            expires_at=expires_at,
            proposal_code=proposal_code,
            allocation_id=allocation_id,
            instrument_code=instrument_code,
            notes=notes or f"microlensing follow-up for {code}",
        )
        store.audit_action(
            actor,
            "microlensing_event.followup",
            code,
            followup_code=followup_code,
            transient_code=linked,
        )
        request["microlensing_event_code"] = code
        request["transient_code"] = linked
        request.update(priority_components(params_of(event), datetime_to_mjd(moment)))
        return request
