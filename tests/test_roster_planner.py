"""Greedy roster planner: fairness, rest, certification, apply."""

from astrovault import roster_planner, shifts, staffing
from astrovault.errors import ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, make_shift, make_staff, raises_code
from tests.test_staff import certify


def _plan(roster: Store, **overrides: object) -> dict:
    kwargs = {
        "site_code": "cerro-alto",
        "from_date": "2027-03-01",
        "to_date": "2027-03-02",
        "shift_kind": "night",
        **overrides,
    }
    return roster_planner.plan_roster(roster, **kwargs)  # type: ignore[arg-type]


def _apply(roster: Store) -> dict:
    return roster_planner.apply_roster_plan(
        roster,
        actor=ACTOR,
        site_code="cerro-alto",
        from_date="2027-03-01",
        to_date="2027-03-02",
        shift_kind="night",
    )


def _require(roster: Store, minimum: int = 1, kind: str = "night") -> None:
    staffing.set_staffing_requirement(
        roster, actor=ACTOR, site_code="cerro-alto", shift_kind=kind, min_staff=minimum
    )


def test_plan_fills_shortfall_fairly(roster: Store) -> None:
    _require(roster)
    make_staff(roster, "op-3", staff_role="operator", home_site_code="cerro-alto")
    plan = _plan(roster, to_date="2027-03-03")
    proposals = plan["proposals"]  # type: ignore[assignment]
    assert plan["fully_staffed"] is True and plan["proposal_count"] == 3
    # Least-loaded first, home site breaks the opening tie, then rotation
    # respects rest: nobody takes consecutive nights (8h rest minimum is
    # met exactly at 16h gap, so load alone drives the rotation).
    assert [row["staff_code"] for row in proposals] == ["op-3", "op-1", "op-2"]
    assert proposals[0]["starts_at"] == "2027-03-01T20:00:00Z"
    assert proposals[0]["ends_at"] == "2027-03-02T04:00:00Z"
    # Dry run wrote nothing.
    assert shifts.list_shifts(roster)[1] == 0


def test_plan_respects_existing_roster_and_rest(roster: Store) -> None:
    _require(roster, minimum=2)
    make_shift(roster)  # op-1 already on 2027-03-01 night
    plan = _plan(roster)
    proposals = plan["proposals"]  # type: ignore[assignment]
    # 03-01 needs one more (op-2). op-1's night shift crosses midnight,
    # so it already counts toward 03-02 coverage; one more is needed
    # there and op-2's 16h gap since the proposed night satisfies rest.
    assert [(row["date"], row["staff_code"]) for row in proposals] == [
        ("2027-03-01", "op-2"),
        ("2027-03-02", "op-2"),
    ]
    assert plan["fully_staffed"] is True


def test_plan_unfilled_and_certification(roster: Store) -> None:
    _require(roster, minimum=2)
    certify(roster, staff_code="op-2", issued_on="2027-01-01", expires_on="2027-12-31")
    plan = _plan(roster, to_date="2027-03-01", required_certification="dome-operations")
    assert plan["proposal_count"] == 1  # only op-2 certified
    assert plan["fully_staffed"] is False
    assert plan["unfilled"] == [
        {"date": "2027-03-01", "min_staff": 2, "already_rostered": 0, "proposed": 1, "deficit": 1}
    ]
    with raises_code(ValidationError, "plan_range_too_long", 2):
        _plan(roster, from_date="2027-01-01", to_date="2027-06-01")


def test_apply_roster_plan_creates_audited_shifts(roster: Store) -> None:
    _require(roster)
    result = _apply(roster)
    assert result["created_count"] == 2 and result["refused"] == []
    assert result["fully_staffed"] is True
    codes = [row["code"] for row in result["created"]]  # type: ignore[attr-defined]
    assert codes[0].startswith("plan-2027-03-01-")
    _rows, total = shifts.list_shifts(roster, site_code="cerro-alto")
    assert total == 2
    # Re-applying finds the requirement already met: no duplicates.
    again = _apply(roster)
    assert again["created_count"] == 0 and again["fully_staffed"] is True
    coverage = staffing.coverage_report(
        roster, site_code="cerro-alto", on_date="2027-03-01", shift_kind="night"
    )
    assert coverage["understaffed"] is False


def test_apply_reports_refused_proposals(roster: Store) -> None:
    _require(roster)
    # Occupy the planner's deterministic code for the first proposal so
    # creation collides; the refusal is reported, later dates still apply.
    plan = _plan(roster)
    first = plan["proposals"][0]  # type: ignore[index]
    make_shift(
        roster,
        f"plan-{first['date']}-{first['staff_code']}",
        staff_code="op-2",
        shift_kind="day",
        starts_at="2027-03-01T08:00:00Z",
        ends_at="2027-03-01T12:00:00Z",
    )
    result = _apply(roster)
    assert result["created_count"] == 1
    assert len(result["refused"]) == 1  # type: ignore[arg-type]
    assert result["refused"][0]["code"] == "shift_exists"  # type: ignore[index]
    assert result["fully_staffed"] is False


def test_plan_guards_and_proposal_spacing(roster: Store) -> None:
    _require(roster, minimum=2)
    make_staff(roster, "op-3", staff_role="operator")
    plan = _plan(roster, to_date="2027-03-01")
    assert plan["proposal_count"] == 2  # third candidate not needed
    with raises_code(ValidationError, "invalid_date_range", 2):
        _plan(roster, from_date="")
    # Proposal spacing arithmetic, directly: overlap and short rest
    # against an earlier proposal both refuse.
    from datetime import datetime, timezone

    member = {"min_rest_minutes": 480}
    window = [
        (
            datetime(2027, 3, 1, 20, tzinfo=timezone.utc),
            datetime(2027, 3, 2, 4, tzinfo=timezone.utc),
        )
    ]
    overlapping = (
        datetime(2027, 3, 2, 0, tzinfo=timezone.utc),
        datetime(2027, 3, 2, 8, tzinfo=timezone.utc),
    )
    assert not roster_planner._fits_proposals(member, window, *overlapping)  # type: ignore[arg-type]
    _require(roster, minimum=1)
    # A member with a two-day rest minimum cannot take consecutive
    # nights in one plan even though no shift exists yet.
    make_staff(roster, "op-4", staff_role="operator", min_rest_minutes=2880)
    from astrovault import staff as staff_domain

    staff_domain.set_staff_status(roster, actor=ACTOR, code="op-1", status="on-leave")
    staff_domain.set_staff_status(roster, actor=ACTOR, code="op-2", status="on-leave")
    staff_domain.set_staff_status(roster, actor=ACTOR, code="op-3", status="on-leave")
    rested = _plan(roster)
    assert rested["proposal_count"] == 1 and rested["fully_staffed"] is False
