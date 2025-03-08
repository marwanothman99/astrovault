"""Stored observing-constraint profiles on proposals.

Exact integer units in the schema (tenths of a degree, tenths of
airmass, whole percent); decimal text at the boundary parsed exactly
with ``parse_decimal_tenths`` so ``1.25`` airmass is refused, never
rounded to a tenth. A profile attaches to a proposal at creation
(network defaults when omitted) and may be revised while the proposal
is live (not rejected or withdrawn); every revision is audited.
Allocations and runs inherit their proposal's profile.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from astrovault import astro, astro_bodies, visibility
from astrovault import registry_common as rc
from astrovault.declarations_operations import TWILIGHT_LEVELS
from astrovault.errors import conflict, refuse, state
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_datetime
from astrovault.validation_numbers import (
    format_tenths,
    parse_decimal_tenths,
    require_int,
    resolve_exact_unit,
)
from astrovault.validation_text import (
    require_actor_code,
    require_choice,
    require_code,
)
from astrovault.visibility import ObservingConstraints

# Column -> (minimum, maximum, network default) in stored units.
_TENTHS_FIELDS = {
    "min_altitude_tenths": (0, 900, 200),
    "max_airmass_tenths": (10, 400, 20),
    "min_moon_separation_tenths": (0, 1800, 0),
}
DEFAULT_MAX_MOON_ILLUMINATION_PERCENT = 100
DEFAULT_TWILIGHT_LEVEL = "astronomical"


def _resolve_tenths(
    column: str, text: str | int | None, exact: int | None, *, with_default: bool
) -> int | None:
    minimum, maximum, default = _TENTHS_FIELDS[column]
    if text is None and exact is None and not with_default:
        return None
    value = resolve_exact_unit(
        text,
        exact,
        parse_decimal_tenths,
        column.removesuffix("_tenths"),
        default=default if with_default else None,
    )
    return require_int(value, column, minimum=minimum, maximum=maximum)


def resolve_constraint_columns(
    *,
    min_altitude_deg: str | int | None = None,
    min_altitude_tenths: int | None = None,
    max_airmass: str | int | None = None,
    max_airmass_tenths: int | None = None,
    max_moon_illumination_percent: int | None = None,
    twilight_level: str | None = None,
    min_moon_separation_deg: str | int | None = None,
    min_moon_separation_tenths: int | None = None,
    with_defaults: bool,
) -> dict[str, object]:
    """Validate constraint inputs into stored columns.

    With ``with_defaults`` every column is present (proposal creation);
    without, only the fields the caller actually gave (partial update).
    """
    columns: dict[str, object] = {}
    for column, text, exact in (
        ("min_altitude_tenths", min_altitude_deg, min_altitude_tenths),
        ("max_airmass_tenths", max_airmass, max_airmass_tenths),
        ("min_moon_separation_tenths", min_moon_separation_deg, min_moon_separation_tenths),
    ):
        value = _resolve_tenths(column, text, exact, with_default=with_defaults)
        if value is not None:
            columns[column] = value
    if max_moon_illumination_percent is not None or with_defaults:
        columns["max_moon_illumination_percent"] = require_int(
            max_moon_illumination_percent
            if max_moon_illumination_percent is not None
            else DEFAULT_MAX_MOON_ILLUMINATION_PERCENT,
            "max_moon_illumination_percent",
            minimum=0,
            maximum=100,
        )
    if twilight_level is not None or with_defaults:
        columns["twilight_level"] = require_choice(
            twilight_level if twilight_level is not None else DEFAULT_TWILIGHT_LEVEL,
            TWILIGHT_LEVELS,
            "twilight_level",
        )
    return columns


def profile_from_row(row: Row) -> ObservingConstraints:
    """The evaluation profile carried by a proposal row."""
    return ObservingConstraints(
        min_altitude_deg=int(row["min_altitude_tenths"]) / 10.0,
        max_airmass=int(row["max_airmass_tenths"]) / 10.0,
        max_moon_illumination_percent=int(row["max_moon_illumination_percent"]),
        min_moon_separation_deg=int(row["min_moon_separation_tenths"]) / 10.0,
        twilight_level=str(row["twilight_level"]),
    )


def enrich_proposal(row: Row) -> Row:
    """Attach formatted constraint fields beside the stored exact units."""
    row["min_altitude_deg"] = format_tenths(int(row["min_altitude_tenths"]))
    row["max_airmass"] = format_tenths(int(row["max_airmass_tenths"]))
    row["min_moon_separation_deg"] = format_tenths(int(row["min_moon_separation_tenths"]))
    return row


def constraints_payload(row: Row) -> dict[str, object]:
    """One proposal's profile: stored units plus display values."""
    payload: dict[str, object] = {"proposal_code": row["code"], "status": row["status"]}
    for column in (
        "min_altitude_tenths",
        "max_airmass_tenths",
        "max_moon_illumination_percent",
        "min_moon_separation_tenths",
        "twilight_level",
    ):
        payload[column] = row[column]
    payload.update(profile_from_row(row).as_dict())
    return payload


def get_proposal_constraints(store: Store, proposal_code: str) -> dict[str, object]:
    proposal_code = require_code(proposal_code, "proposal_code")
    return constraints_payload(store.fetch("proposals", proposal_code, "proposal"))


def set_proposal_constraints(
    store: Store,
    *,
    actor: str,
    proposal_code: str,
    twilight_level: str | None = None,
    max_moon_illumination_percent: int | None = None,
    min_moon_separation_deg: str | int | None = None,
    min_moon_separation_tenths: int | None = None,
    min_altitude_deg: str | int | None = None,
    min_altitude_tenths: int | None = None,
    max_airmass: str | int | None = None,
    max_airmass_tenths: int | None = None,
) -> dict[str, object]:
    """Revise part of a live proposal's profile; audited, partial update."""
    actor, proposal_code = require_actor_code(actor, proposal_code, "proposal_code")
    columns = resolve_constraint_columns(
        twilight_level=twilight_level,
        max_moon_illumination_percent=max_moon_illumination_percent,
        min_moon_separation_deg=min_moon_separation_deg,
        min_moon_separation_tenths=min_moon_separation_tenths,
        min_altitude_deg=min_altitude_deg,
        min_altitude_tenths=min_altitude_tenths,
        max_airmass=max_airmass,
        max_airmass_tenths=max_airmass_tenths,
        with_defaults=False,
    )
    if not columns:
        raise refuse("no_constraints_given", "give at least one constraint to revise")
    with store.transaction():
        proposal = store.fetch("proposals", proposal_code, "proposal")
        if proposal["status"] in ("rejected", "withdrawn"):
            raise state(
                "proposal_closed",
                f"proposal {proposal_code} is {proposal['status']}; "
                "its constraints are part of the closed record",
            )
        rc.update_row(store, "proposals", proposal_code, columns)
        store.audit_action(actor, "proposal.set_constraints", proposal_code, dict(columns))
        return constraints_payload(store.fetch("proposals", proposal_code, "proposal"))


def proposal_for_run(store: Store, run_code: str) -> Row:
    """The proposal a run is charged to, via its allocation."""
    row = store.query_one(
        "SELECT p.* FROM observing_runs r "
        "JOIN allocations a ON a.id = r.allocation_id "
        "JOIN proposals p ON p.code = a.proposal_code WHERE r.code = ?",
        (run_code,),
    )
    assert row is not None  # noqa: S101 - run verified by caller, FKs join through
    return row


def site_for_telescope(store: Store, telescope_code: str) -> Row:
    """The site hosting a telescope (its latitude/longitude drive astro)."""
    telescope = store.fetch("telescopes", telescope_code, "telescope")
    return store.fetch("sites", str(telescope["site_code"]), "site")


def window_instants(starts: datetime, ends: datetime) -> list[datetime]:
    """Start, midpoint, and end of a window: the sampled instants."""
    return [starts, starts + timedelta(seconds=(ends - starts).total_seconds() / 2.0), ends]


def _violation_summary(violations: list[dict[str, object]]) -> str:
    return ", ".join(f"{item['code']} at {item['at']}" for item in violations[:4]) + (
        f" and {len(violations) - 4} more" if len(violations) > 4 else ""
    )


def enforce_allocation_window(
    store: Store, *, allocation_id: int, telescope_code: str, starts: datetime, ends: datetime
) -> None:
    """Refuse a run window violating twilight/Moon-illumination limits.

    Run creation has no targets yet, so this checks the window itself
    against the proposal profile; target altitude/airmass/Moon
    separation are enforced per target when planning (add-target with
    enforcement) and reported any time by ``run check-visibility``.
    """
    proposal = store.query_one(
        "SELECT p.* FROM allocations a JOIN proposals p ON p.code = a.proposal_code "
        "WHERE a.id = ?",
        (allocation_id,),
    )
    assert proposal is not None  # noqa: S101 - allocation verified by caller
    profile = profile_from_row(proposal)
    site = site_for_telescope(store, telescope_code)
    violations: list[dict[str, object]] = []
    for moment in window_instants(starts, ends):
        sun_altitude = astro_bodies.solar_altitude_degrees(
            moment, float(site["latitude_deg"]), float(site["longitude_deg"])
        )
        if sun_altitude > -profile.depression_deg:
            violations.append(
                {
                    "code": "twilight_not_dark",
                    "at": astro_bodies.format_instant(moment),
                    "measured": astro.rounded(sun_altitude),
                    "required": -profile.depression_deg,
                }
            )
        illumination = astro_bodies.moon_illumination(moment) * 100.0
        if illumination > profile.max_moon_illumination_percent:
            violations.append(
                {
                    "code": "moon_illumination_above_maximum",
                    "at": astro_bodies.format_instant(moment),
                    "measured": astro.rounded(illumination, 1),
                    "required": float(profile.max_moon_illumination_percent),
                }
            )
    if violations:
        raise conflict(
            "visibility_violation",
            f"run window violates {proposal['code']} constraints: "
            + _violation_summary(violations),
        )


def enforce_target_on_run(store: Store, *, run: Row, target: Row) -> None:
    """Refuse planning a target that violates the profile on this run."""
    proposal = proposal_for_run(store, str(run["code"]))
    profile = profile_from_row(proposal)
    site = site_for_telescope(store, str(run["telescope_code"]))
    starts = parse_datetime(str(run["starts_at"]), "starts_at")
    ends = parse_datetime(str(run["ends_at"]), "ends_at")
    violations: list[dict[str, object]] = []
    for moment in window_instants(starts, ends):
        evaluation = visibility.evaluate_instant(
            latitude_deg=float(site["latitude_deg"]),
            longitude_deg=float(site["longitude_deg"]),
            ra_deg=float(target["ra_deg"]),
            dec_deg=float(target["dec_deg"]),
            moment=moment,
            constraints=profile,
        )
        found = evaluation["violations"]
        assert isinstance(found, list)  # noqa: S101 - built by evaluate_instant
        for violation in found:
            violations.append({**violation, "at": evaluation["at"]})
    if violations:
        raise conflict(
            "visibility_violation",
            f"target {target['code']} violates {proposal['code']} constraints "
            f"on run {run['code']}: " + _violation_summary(violations),
        )
