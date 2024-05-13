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

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import TWILIGHT_LEVELS
from astrovault.errors import StateError, ValidationError
from astrovault.store import Row, Store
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
    value = v.resolve_exact_unit(
        text,
        exact,
        v.parse_decimal_tenths,
        column.removesuffix("_tenths"),
        default=default if with_default else None,
    )
    return v.require_int(value, column, minimum=minimum, maximum=maximum)


def resolve_constraint_columns(
    *,
    min_altitude_deg: str | int | None = None,
    min_altitude_tenths: int | None = None,
    max_airmass: str | int | None = None,
    max_airmass_tenths: int | None = None,
    max_moon_illumination_percent: int | None = None,
    min_moon_separation_deg: str | int | None = None,
    min_moon_separation_tenths: int | None = None,
    twilight_level: str | None = None,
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
        columns["max_moon_illumination_percent"] = v.require_int(
            max_moon_illumination_percent
            if max_moon_illumination_percent is not None
            else DEFAULT_MAX_MOON_ILLUMINATION_PERCENT,
            "max_moon_illumination_percent",
            minimum=0,
            maximum=100,
        )
    if twilight_level is not None or with_defaults:
        columns["twilight_level"] = v.require_choice(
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
    row["min_altitude_deg"] = v.format_tenths(int(row["min_altitude_tenths"]))
    row["max_airmass"] = v.format_tenths(int(row["max_airmass_tenths"]))
    row["min_moon_separation_deg"] = v.format_tenths(int(row["min_moon_separation_tenths"]))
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
    proposal_code = v.require_code(proposal_code, "proposal_code")
    return constraints_payload(store.fetch("proposals", proposal_code, "proposal"))


def set_proposal_constraints(
    store: Store,
    *,
    actor: str,
    proposal_code: str,
    min_altitude_deg: str | int | None = None,
    min_altitude_tenths: int | None = None,
    max_airmass: str | int | None = None,
    max_airmass_tenths: int | None = None,
    max_moon_illumination_percent: int | None = None,
    min_moon_separation_deg: str | int | None = None,
    min_moon_separation_tenths: int | None = None,
    twilight_level: str | None = None,
) -> dict[str, object]:
    """Revise part of a live proposal's profile; audited, partial update."""
    actor = v.require_actor(actor)
    proposal_code = v.require_code(proposal_code, "proposal_code")
    columns = resolve_constraint_columns(
        min_altitude_deg=min_altitude_deg,
        min_altitude_tenths=min_altitude_tenths,
        max_airmass=max_airmass,
        max_airmass_tenths=max_airmass_tenths,
        max_moon_illumination_percent=max_moon_illumination_percent,
        min_moon_separation_deg=min_moon_separation_deg,
        min_moon_separation_tenths=min_moon_separation_tenths,
        twilight_level=twilight_level,
        with_defaults=False,
    )
    if not columns:
        raise ValidationError("give at least one constraint to revise", code="no_constraints_given")
    with store.transaction():
        proposal = store.fetch("proposals", proposal_code, "proposal")
        if proposal["status"] in ("rejected", "withdrawn"):
            raise StateError(
                f"proposal {proposal_code} is {proposal['status']}; "
                "its constraints are part of the closed record",
                code="proposal_closed",
            )
        rc.update_row(store, "proposals", proposal_code, columns)
        store.audit(actor, "proposal.set_constraints", "proposal", proposal_code, dict(columns))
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
