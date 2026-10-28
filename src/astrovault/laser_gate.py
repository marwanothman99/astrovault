"""The laser propagation safety gate: every blocker, stated at once.

The gate consults the laser and AO system lifecycle, the shutter
log, aircraft avoidance windows, the network's safety interlocks,
and environmental conditions at the session start. It is a pure
report over stored state: the check command prints it, and the
propagate act refuses on its first blocker. Unknown conditions
warn through ``conditions_status`` without blocking, matching run
starts and enclosure opening.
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
