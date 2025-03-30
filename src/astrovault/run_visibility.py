"""Visibility check for a booked run against its proposal constraints.

Every planned target is evaluated at the run's start, midpoint, and
end. The report is a partial answer when anything violates: it prints
in full (per-target geometry plus a flat violation list) and the CLI
exits 1. An empty plan is trivially ok and says so.
"""

from __future__ import annotations

from astrovault import constraints as constraint_profiles
from astrovault import visibility
from astrovault.run_targets import list_run_targets
from astrovault.runs import fetch_run
from astrovault.store import Store
from astrovault.validation_dates import parse_datetime
from astrovault.validation_text import require_code


def check_run_visibility(store: Store, run_code: str) -> dict[str, object]:
    run_code = require_code(run_code, "run_code")
    run = fetch_run(store, run_code)
    proposal = constraint_profiles.proposal_for_run(store, run_code)
    profile = constraint_profiles.profile_from_row(proposal)
    site = constraint_profiles.site_for_telescope(store, str(run["telescope_code"]))
    starts = parse_datetime(str(run["starts_at"]), "starts_at")
    ends = parse_datetime(str(run["ends_at"]), "ends_at")
    instants = constraint_profiles.window_instants(starts, ends)
    plan, _total = list_run_targets(store, run_code)
    targets: list[dict[str, object]] = []
    violations: list[dict[str, object]] = []
    for entry in plan:
        evaluations = [
            visibility.evaluate_instant(
                latitude_deg=float(site["latitude_deg"]),
                longitude_deg=float(site["longitude_deg"]),
                ra_deg=float(entry["ra_deg"]),
                dec_deg=float(entry["dec_deg"]),
                moment=moment,
                constraints=profile,
            )
            for moment in instants
        ]
        target_violations: list[dict[str, object]] = []
        for evaluation in evaluations:
            found = evaluation["violations"]
            assert isinstance(found, list)  # noqa: S101 - built by evaluate_instant
            for violation in found:
                record: dict[str, object] = {
                    "target_code": entry["target_code"],
                    "at": evaluation["at"],
                    **violation,
                }
                target_violations.append(record)
                violations.append(record)
        targets.append(
            {
                "target_code": entry["target_code"],
                "sequence": entry["sequence"],
                "planned_minutes": entry["planned_minutes"],
                "priority": entry["priority"],
                "evaluations": evaluations,
                "violations": target_violations,
                "ok": not target_violations,
            }
        )
    report: dict[str, object] = {
        "run_code": run_code,
        "proposal_code": proposal["code"],
        "site_code": site["code"],
        "telescope_code": run["telescope_code"],
        "starts_at": run["starts_at"],
        "ends_at": run["ends_at"],
        "constraints": profile.as_dict(),
        "targets": targets,
        "violations": violations,
        "violation_count": len(violations),
        "ok": not violations,
    }
    if not plan:
        report["note"] = "run has no planned targets; nothing to check"
    return report
