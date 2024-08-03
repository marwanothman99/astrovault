"""Workload and certification-expiry reports; shift candidate dry-run."""

from astrovault import shifts, staff, staffing
from astrovault.errors import ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, make_shift, raises_code
from tests.test_staff import certify


def test_workload_report_hand_computed(roster: Store) -> None:
    make_shift(roster)  # op-1 night 480, starts 2027-03-01
    make_shift(
        roster,
        "shift-2",
        shift_kind="on-call",
        starts_at="2027-03-03T00:00:00Z",
        ends_at="2027-03-03T12:00:00Z",
    )  # op-1 on-call 720 (rest gap from shift-1 is over a day)
    make_shift(roster, "shift-3", staff_code="op-2")  # op-2 night 480
    make_shift(
        roster,
        "shift-4",
        staff_code="op-2",
        shift_kind="day",
        starts_at="2027-03-05T08:00:00Z",
        ends_at="2027-03-05T12:00:00Z",
    )
    shifts.set_shift_status(roster, actor=ACTOR, code="shift-4", status="cancelled")
    shifts.set_shift_status(roster, actor=ACTOR, code="shift-3", status="completed")
    report = staffing.workload_report(roster, from_date="2027-03-01", to_date="2027-03-31")
    rows = {row["staff_code"]: row for row in report["rows"]}  # type: ignore[attr-defined]
    assert rows["op-1"]["shift_count"] == 2
    assert rows["op-1"]["total_minutes"] == 1200
    assert rows["op-1"]["night_minutes"] == 480
    assert rows["op-1"]["on_call_minutes"] == 720
    assert rows["op-2"]["total_minutes"] == 480  # cancelled day shift adds none
    assert rows["op-2"]["completed_count"] == 1 and rows["op-2"]["cancelled_count"] == 1
    assert report["totals"] == {"staff_count": 2, "shift_count": 3, "total_minutes": 1680}
    assert report["rows"][0]["staff_code"] == "op-1"  # busiest first  # type: ignore[index]
    march_first = staffing.workload_report(
        roster, from_date="2027-03-01", to_date="2027-03-01", site_code="cerro-alto"
    )
    assert march_first["totals"]["total_minutes"] == 960  # type: ignore[index]
    empty = staffing.workload_report(roster, from_date="2027-04-01", to_date="2027-04-30")
    assert empty["rows"] == [] and empty["totals"]["staff_count"] == 0  # type: ignore[index]
    with raises_code(ValidationError, "invalid_date_range", 2):
        staffing.workload_report(roster, from_date="2027-03-31", to_date="2027-03-01")


def test_certification_expiry_report_latest_only(roster: Store) -> None:
    certify(roster, issued_on="2026-01-01", expires_on="2026-12-31")  # expired, superseded
    certify(roster, issued_on="2027-01-01", expires_on="2027-06-30")  # renewal
    certify(
        roster,
        staff_code="op-2",
        certification="laser-safety",
        issued_on="2026-06-01",
        expires_on="2027-03-15",
    )
    certify(
        roster,
        staff_code="op-2",
        certification="first-aid",
        issued_on="2025-01-01",
        expires_on="2027-02-01",
    )
    report = staffing.certification_expiry_report(roster, as_of="2027-03-01", within_days=30)
    rows = report["rows"]  # type: ignore[assignment]
    assert [(row["staff_code"], row["certification"]) for row in rows] == [
        ("op-2", "first-aid"),
        ("op-2", "laser-safety"),
    ]
    assert rows[0]["certification_status"] == "expired"
    assert rows[0]["days_until_expiry"] == -28
    assert rows[1]["certification_status"] == "valid"
    assert rows[1]["days_until_expiry"] == 14
    assert report["expired_count"] == 1 and report["expiring_count"] == 1
    wider = staffing.certification_expiry_report(roster, as_of="2027-03-01", within_days=180)
    assert wider["total"] == 3  # op-1 renewal enters the horizon, old row never does
    staff.set_staff_status(roster, actor=ACTOR, code="op-2", status="departed")
    after = staffing.certification_expiry_report(roster, as_of="2027-03-01", within_days=30)
    assert after["total"] == 0  # departed staff leave the worklist
    with raises_code(ValidationError, "out_of_range", 2):
        staffing.certification_expiry_report(roster, within_days=-1)


def test_shift_candidate_dry_run(roster: Store) -> None:
    make_shift(roster)
    candidate = {
        "staff_code": "op-2",
        "site_code": "cerro-alto",
        "shift_kind": "night",
        "starts_at": "2027-03-01T20:00:00Z",
        "ends_at": "2027-03-02T04:00:00Z",
    }
    result = shifts.check_shift_candidate(roster, **candidate)  # type: ignore[arg-type]
    assert result["ok"] is True and result["duration_minutes"] == 480
    clash = shifts.check_shift_candidate(roster, **{**candidate, "staff_code": "op-1"})  # type: ignore[arg-type]
    assert clash["ok"] is False and clash["conflict_code"] == "shift_overlap"
    assert "shift-1" in str(clash["message"])
    rest = shifts.check_shift_candidate(
        roster,
        **{
            **candidate,
            "staff_code": "op-1",
            "starts_at": "2027-03-02T08:00:00Z",
            "ends_at": "2027-03-02T12:00:00Z",
        },  # type: ignore[arg-type]
    )
    assert rest["conflict_code"] == "shift_rest_violation"
    ghost = shifts.check_shift_candidate(roster, **{**candidate, "staff_code": "ghost-1"})  # type: ignore[arg-type]
    assert ghost["ok"] is False and ghost["conflict_code"] == "staff_member_not_found"
    cert = shifts.check_shift_candidate(
        roster,
        **{**candidate, "required_certification": "cryogenics"},  # type: ignore[arg-type]
    )
    assert cert["conflict_code"] == "certification_missing"
    # Dry-run wrote nothing.
    _rows, total = shifts.list_shifts(roster)
    assert total == 1
    with raises_code(ValidationError, "invalid_choice", 2):
        shifts.check_shift_candidate(roster, **{**candidate, "shift_kind": "graveyard"})  # type: ignore[arg-type]
