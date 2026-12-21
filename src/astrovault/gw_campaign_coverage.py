"""Campaign coverage and latency, derived from linked runs.

Covered probability is the sum over distinct tiles that completed
linked runs covered. A run linked with a named tile covers that
tile. A run linked without one covers every active tile whose
centre lies within the tile's own radius of any target planned on
the run -- the documented approximation: the run pointed at its
targets, and a tile centred inside its own radius of a target is
treated as imaged. Distinct tiles count once however many runs
covered them, because probability mass does not accumulate by
re-imaging. Superseded tiles named explicitly still count: the
run covered that sky under the map as it then stood.

Latency is detection to first observation: the earliest linked
run that started or completed, minus the event detection instant,
in whole minutes. Scheduled-but-not-started runs report a
separate scheduled latency, because a plan is not an observation
and conflating them would flatter every response time. Either
figure is null when no such run exists, never zero.

``ok`` is true when covered probability reaches the campaign
target; the CLI exits partial while it does not, printing the
full report either way so the shortfall is a number, not a mood.
Reading latency honestly
------------------------
Two latencies are stated because they answer different
questions. Scheduled latency measures how fast the network
reacted on paper: detection to the first linked run's planned
start. Observed latency measures how fast photons actually
arrived: detection to the first run that started or completed.
A campaign can look responsive by the first figure and slow by
the second when weather, daylight, or a competing target of
opportunity intervened, and quoting only the scheduled figure
would flatter the response. Both are null, never zero, when no
linked run qualifies, because zero minutes is a claim about
speed that an empty campaign has not earned.

Covered, uncovered, and unmapped
--------------------------------
Three residuals are easy to confuse and are stated separately.
Covered probability is mass inside tiles completed runs
searched. Uncovered tile probability is declared mass no
completed run searched yet -- the work remaining. Uncovered
remainder is certainty minus covered, which includes both the
uncovered tiles and the probability the map never claimed.
A campaign can therefore finish its tiles and still leave a
remainder, when the map itself claimed less than certainty;
that remainder belongs to the alert, not to the telescopes,
and the report keeps the two apart so a complete search of an
incomplete map is not read as a failed search.

Reviewing a finished campaign
-----------------------------
After the event, the campaign record should let a reviewer
reconstruct the response without interviewing the operators:
which telescopes were promised, which runs were linked and in
what order, which tiles those runs named, and where the
coverage fell short of the target the campaign set itself.
That reconstruction is why links, assignments, and statuses
are separate audited facts rather than fields edited in place.
A reviewer who finds a shortfall can then ask the precise
question -- was the map incomplete, was the weather against
the network, or did the plan spend its blocks badly -- and
each answer points at a different part of the record.

"""

from __future__ import annotations

from typing import Any

from astrovault import astro
from astrovault import validation_text as vt
from astrovault.coordinates import MICROARCSEC_PER_DEGREE
from astrovault.skymap_tiles import active_tiles
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_datetime

OBSERVED_RUN_STATUSES = ("in_progress", "completed")


def _linked_runs(store: Store, campaign_code: str) -> list[Row]:
    return store.query(
        "SELECT o.tile_code AS tile_code, o.followup_code AS followup_code, "
        "r.code AS run_code, r.status AS run_status, r.telescope_code AS telescope_code, "
        "r.starts_at AS starts_at, r.ends_at AS ends_at "
        "FROM gw_campaign_observations o JOIN observing_runs r ON r.code = o.run_code "
        "WHERE o.campaign_code = ? ORDER BY r.starts_at, o.id",
        (campaign_code,),
    )


def _run_targets(store: Store, run_code: str) -> list[Row]:
    return store.query(
        "SELECT t.code AS code, t.ra_deg AS ra_deg, t.dec_deg AS dec_deg "
        "FROM run_targets rt JOIN targets t ON t.code = rt.target_code "
        "WHERE rt.run_code = ? ORDER BY rt.sequence",
        (run_code,),
    )


def _covered_tiles(
    store: Store, *, gw_event_code: str, runs: list[Row]
) -> tuple[set[str], dict[str, int]]:
    """Distinct covered tile codes and their probability by code."""
    tiles = {str(tile["code"]): tile for tile in active_tiles(store, gw_event_code)}
    covered: set[str] = set()
    probability: dict[str, int] = {}
    for run in runs:
        if run["run_status"] != "completed":
            continue
        named = run["tile_code"]
        if named is not None:
            tile = store.fetch("skymap_tiles", str(named), "skymap_tile")
            covered.add(str(named))
            probability[str(named)] = int(tile["probability_bps"])
            continue
        for target in _run_targets(store, str(run["run_code"])):
            for code, tile in tiles.items():
                if code in covered:
                    continue
                separation = astro.angular_separation_degrees(
                    float(target["ra_deg"]),
                    float(target["dec_deg"]),
                    int(tile["ra_microarcsec"]) / MICROARCSEC_PER_DEGREE,
                    int(tile["dec_microarcsec"]) / MICROARCSEC_PER_DEGREE,
                )
                if separation <= int(tile["radius_deg_tenths"]) / 10.0:
                    covered.add(code)
                    probability[code] = int(tile["probability_bps"])
    return covered, probability


def campaign_coverage(store: Store, code: str) -> dict[str, Any]:
    """Covered probability, latency, and response counts for a campaign."""
    code = vt.require_code(code)
    campaign = store.fetch("gw_campaigns", code, "gw_campaign")
    event = store.fetch("gw_events", str(campaign["gw_event_code"]), "gw_event")
    runs = _linked_runs(store, code)
    covered, probability = _covered_tiles(
        store, gw_event_code=str(campaign["gw_event_code"]), runs=runs
    )
    covered_bps = sum(probability.values())
    tiles = active_tiles(store, str(campaign["gw_event_code"]))
    total_tile_bps = sum(int(tile["probability_bps"]) for tile in tiles)
    detected = parse_datetime(str(event["detected_at"]), "detected_at")

    def latency(statuses: tuple[str, ...]) -> tuple[str | None, int | None]:
        starts = [str(run["starts_at"]) for run in runs if run["run_status"] in statuses]
        if not starts:
            return None, None
        first = min(starts)
        minutes = int((parse_datetime(first, "starts_at") - detected).total_seconds()) // 60
        return first, minutes

    first_observed_at, latency_minutes = latency(OBSERVED_RUN_STATUSES)
    first_scheduled_at, scheduled_latency = latency(
        ("scheduled", "in_progress", "completed", "interrupted")
    )
    telescopes = store.query_one(
        "SELECT COUNT(*) AS n FROM gw_campaign_telescopes WHERE campaign_code = ?", (code,)
    )
    assert telescopes is not None  # noqa: S101 - aggregate always returns one row
    return {
        "campaign_code": code,
        "gw_event_code": campaign["gw_event_code"],
        "campaign_status": campaign["status"],
        "target_probability_bps": int(campaign["target_probability_bps"]),
        "total_tile_probability_bps": total_tile_bps,
        "covered_probability_bps": covered_bps,
        "covered_tile_codes": sorted(covered),
        "uncovered_tile_probability_bps": total_tile_bps - covered_bps,
        "uncovered_remainder_bps": 10_000 - covered_bps,
        "assigned_telescopes": int(telescopes["n"]),
        "linked_runs": len(runs),
        "completed_runs": sum(1 for run in runs if run["run_status"] == "completed"),
        "followup_links": sum(1 for run in runs if run["followup_code"] is not None),
        "detected_at": event["detected_at"],
        "first_observation_at": first_observed_at,
        "latency_minutes": latency_minutes,
        "first_scheduled_at": first_scheduled_at,
        "scheduled_latency_minutes": scheduled_latency,
        "approximation": (
            "a completed run covers its named tile, or active tiles centred "
            "within their own radius of a planned run target"
        ),
        "ok": covered_bps >= int(campaign["target_probability_bps"]),
    }
