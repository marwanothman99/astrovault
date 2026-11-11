"""The laser propagation safety gate: every blocker, stated at once.

The gate consults the laser and AO system lifecycle, the shutter
log, aircraft avoidance windows, the network's safety interlocks,
and environmental conditions at the session start. It is a pure
report over stored state: the check command prints it, and the
propagate act refuses on its first blocker. Unknown conditions
warn through ``conditions_status`` without blocking, matching run
starts and enclosure opening.

All blockers, stated at once
---------------------------
The gate returns every blocker rather than the first, because the
fixes belong to different people. The laser operator can open the
shutter, the safety officer owns the interlock, nobody can move an
aircraft, and the weather will do what it does. Reporting one
blocker at a time would serialise those conversations across
repeated failed attempts, each attempt looking like progress. A
complete list lets the team work in parallel and lets the check
command serve as the pre-flight brief: everything standing between
this session and the sky, on one screen.

Unknown conditions warn, unsafe conditions block
------------------------------------------------
Environmental evaluation can return unknown when sensors are stale
or a site has no thresholds declared. Blocking on unknown would
ground the laser whenever a weather station hiccups, teaching
operators to route around the gate; ignoring unknown entirely would
hide a genuine blind spot. The compromise matches run starts and
enclosure opening elsewhere in the network: unknown is reported in
the payload where the approver must see it, and unsafe -- a measured
breach of a declared threshold -- blocks outright. Consistency
matters here, because an operator who learns that unknown blocks
lasers but not enclosures will eventually guess wrong under time
pressure.

Interlocks are read through the run-asset lens
----------------------------------------------
The gate asks which interlocks cover the laser's site, telescope,
and instrument, reusing the same asset resolution that run starts
use. A laser-specific interlock query would eventually disagree
with the run query about what an interlock covers, and the
disagreement would surface as a propagation allowed during a
lockout that blocked observing -- or the reverse, a laser grounded
by an interlock nobody else honoured. One resolution path means
one meaning for "engaged", everywhere.

The gate evaluates at session start
-----------------------------------
Conditions and avoidance are evaluated against the propagation
window, not the moment of the check, because a window declared for
tonight must block tonight's session even when checked this
morning, and a window that ended an hour ago must not block a
session starting now. Evaluating at the session's own start makes
check and propagate agree whenever the world has not changed in
between, which is the property that makes check worth running.

Blockers name their subject
---------------------------
Each blocker carries the code of the thing that blocks -- the
window, the interlock, the system -- so the operator fixes the
right record instead of hunting. A bare "blocked" verdict would
send three people to check three systems; named blockers send each
fix to its owner directly.

A clear gate still reports conditions status
-------------------------------------------
Even when nothing blocks, the check payload states the conditions
status, so an approver sees "unknown" and decides with eyes open
rather than assuming silence means measured safety. The absence of
blockers and the quality of the evidence are separate facts, and
both are reported.

The check command and propagate share one evaluation
---------------------------------------------------
Both call the same blocker computation, so a clear check followed
by an unchanged world cannot produce a refused propagation. Two
implementations of the gate would eventually disagree, and the
disagreement would be discovered at the worst moment.

Maintenance status blocks like offline
-------------------------------------
A laser or system in maintenance is not operational and blocks
propagation with the same code; the payload names the status so
the operator knows whether to wait or to recommission.

Interlock blockers name the interlock
-------------------------------------
The operator is sent to the specific lockout, not to a search.

Every blocker is reported together
----------------------------------
Fixes belong to different people and proceed in parallel.

Unknown conditions warn, unsafe block
-------------------------------------
Matching run starts and enclosure opening.

The gate reads interlocks through the same asset resolution run
starts use, so an engaged interlock means one thing across the
whole registry and never two things on the same night.
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault import vocab_ao as va
from astrovault.ao_common import parse_window
from astrovault.interlocks import engaged_interlocks_for_run
from astrovault.laser_safety import overlapping_avoidance, require_laser, shutter_state
from astrovault.safety_common import RunAssets
from astrovault.site_thresholds import evaluate_conditions
from astrovault.store import Row, Store


def _laser_context(store: Store, guide_star_code: str) -> tuple[Row, Row, Row]:
    """The laser, its AO system, and its telescope, fetched in order."""
    laser = require_laser(store, guide_star_code)
    system = store.fetch("ao_systems", str(laser["ao_system_code"]), "ao_system")
    telescope = store.fetch("telescopes", str(system["telescope_code"]), "telescope")
    return laser, system, telescope


def propagation_blockers(
    store: Store, guide_star_code: str, starts_at: str, ends_at: str
) -> dict[str, object]:
    """Every safety blocker for one laser window, stated at once."""
    laser, system, telescope = _laser_context(store, guide_star_code)
    site_code = str(telescope["site_code"])
    blockers: list[dict[str, object]] = []
    if laser["status"] != "operational":
        blockers.append(
            {
                "code": "laser_not_operational",
                "message": f"laser {guide_star_code} is {laser['status']}",
            }
        )
    if system["status"] != "operational":
        blockers.append(
            {
                "code": "ao_system_not_operational",
                "message": f"ao system {system['code']} is {system['status']}",
            }
        )
    current_shutter = shutter_state(store, guide_star_code)
    if current_shutter != "open":
        blockers.append(
            {
                "code": "laser_shutter_closed",
                "message": f"laser {guide_star_code} shutter is closed",
            }
        )
    for window in overlapping_avoidance(store, site_code, starts_at, ends_at):
        blockers.append(
            {
                "code": "aircraft_avoidance_active",
                "message": (
                    f"aircraft avoidance window {window['id']} at {site_code} "
                    f"{window['starts_at']}..{window['ends_at']}: {window['reason']}"
                ),
                "window_id": window["id"],
            }
        )
    assets = RunAssets(
        site_code=site_code,
        telescope_code=str(system["telescope_code"]),
        instrument_code=(
            str(system["instrument_code"]) if system["instrument_code"] is not None else None
        ),
    )
    for interlock in engaged_interlocks_for_run(store, assets):
        blockers.append(
            {
                "code": "safety_interlock_engaged",
                "message": (
                    f"safety interlock {interlock['code']} "
                    f"({interlock['interlock_type']}, {interlock['scope_type']} "
                    f"{interlock['scope_code']}) is engaged: {interlock['reason']}"
                ),
                "interlock_code": interlock["code"],
            }
        )
    evaluation = evaluate_conditions(store, site_code, at=starts_at)
    if evaluation["status"] == "unsafe":
        breaches = evaluation["breaches"]
        assert isinstance(breaches, list)  # noqa: S101 - built by evaluate_conditions
        named = ", ".join(
            f"{breach['threshold']} {breach['observed']} over limit {breach['limit']}"
            for breach in breaches
        )
        blockers.append(
            {
                "code": "conditions_unsafe",
                "message": f"conditions at {site_code} are unsafe at {starts_at} ({named})",
            }
        )
    return {
        "guide_star_code": guide_star_code,
        "ao_system_code": system["code"],
        "site_code": site_code,
        "starts_at": starts_at,
        "ends_at": ends_at,
        "shutter_state": current_shutter,
        "conditions_status": evaluation["status"],
        "blockers": blockers,
        "ok": not blockers,
    }


def check_propagation(
    store: Store, *, guide_star_code: str, starts_at: str, ends_at: str
) -> dict[str, object]:
    """The gating report for a stated laser window; partial if blocked."""
    guide_star_code = vt.require_code(guide_star_code, "guide_star_code")
    starts_text, ends_text, minutes = parse_window(
        starts_at, ends_at, max_minutes=va.MAX_PROPAGATION_MINUTES, noun="propagation"
    )
    report = propagation_blockers(store, guide_star_code, starts_text, ends_text)
    report["minutes"] = minutes
    return report
