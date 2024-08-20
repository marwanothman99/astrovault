"""Workload and certification-expiry reports; shift candidate dry-run."""

from astrovault import roster_reports, shifts, staff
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
    report = roster_reports.workload_report(roster, from_date="2027-03-01", to_date="2027-03-31")
    rows = {row["staff_code"]: row for row in report["rows"]}  # type: ignore[attr-defined]
    assert rows["op-1"]["shift_count"] == 2
    assert rows["op-1"]["total_minutes"] == 1200
    assert rows["op-1"]["night_minutes"] == 480
    assert rows["op-1"]["on_call_minutes"] == 720
    assert rows["op-2"]["total_minutes"] == 480  # cancelled day shift adds none
    assert rows["op-2"]["completed_count"] == 1 and rows["op-2"]["cancelled_count"] == 1
    assert report["totals"] == {"staff_count": 2, "shift_count": 3, "total_minutes": 1680}
    assert report["rows"][0]["staff_code"] == "op-1"  # busiest first  # type: ignore[index]
    march_first = roster_reports.workload_report(
        roster, from_date="2027-03-01", to_date="2027-03-01", site_code="cerro-alto"
    )
    assert march_first["totals"]["total_minutes"] == 960  # type: ignore[index]
    empty = roster_reports.workload_report(roster, from_date="2027-04-01", to_date="2027-04-30")
    assert empty["rows"] == [] and empty["totals"]["staff_count"] == 0  # type: ignore[index]
    with raises_code(ValidationError, "invalid_date_range", 2):
        roster_reports.workload_report(roster, from_date="2027-03-31", to_date="2027-03-01")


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
    report = roster_reports.certification_expiry_report(roster, as_of="2027-03-01", within_days=30)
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
    wider = roster_reports.certification_expiry_report(roster, as_of="2027-03-01", within_days=180)
    assert wider["total"] == 3  # op-1 renewal enters the horizon, old row never does
    staff.set_staff_status(roster, actor=ACTOR, code="op-2", status="departed")
    after = roster_reports.certification_expiry_report(roster, as_of="2027-03-01", within_days=30)
    assert after["total"] == 0  # departed staff leave the worklist
    with raises_code(ValidationError, "out_of_range", 2):
        roster_reports.certification_expiry_report(roster, within_days=-1)


def test_shift_candidate_dry_run(roster: Store) -> None:
    make_shift(roster)
    candidate = {
        "staff_code": "op-2",
        "site_code": "cerro-alto",
        "shift_kind": "night",
        "starts_at": "2027-03-01T20:00:00Z",
        "ends_at": "2027-03-02T04:00:00Z",
    }
    result = roster_reports.check_shift_candidate(roster, **candidate)  # type: ignore[arg-type]
    assert result["ok"] is True and result["duration_minutes"] == 480
    clash = roster_reports.check_shift_candidate(roster, **{**candidate, "staff_code": "op-1"})  # type: ignore[arg-type]
    assert clash["ok"] is False and clash["conflict_code"] == "shift_overlap"
    assert "shift-1" in str(clash["message"])
    rest = roster_reports.check_shift_candidate(
        roster,
        **{
            **candidate,
            "staff_code": "op-1",
            "starts_at": "2027-03-02T08:00:00Z",
            "ends_at": "2027-03-02T12:00:00Z",
        },  # type: ignore[arg-type]
    )
    assert rest["conflict_code"] == "shift_rest_violation"
    ghost = roster_reports.check_shift_candidate(roster, **{**candidate, "staff_code": "ghost-1"})  # type: ignore[arg-type]
    assert ghost["ok"] is False and ghost["conflict_code"] == "staff_member_not_found"
    cert = roster_reports.check_shift_candidate(
        roster,
        **{**candidate, "required_certification": "cryogenics"},  # type: ignore[arg-type]
    )
    assert cert["conflict_code"] == "certification_missing"
    # Dry-run wrote nothing.
    _rows, total = shifts.list_shifts(roster)
    assert total == 1
    with raises_code(ValidationError, "invalid_choice", 2):
        roster_reports.check_shift_candidate(roster, **{**candidate, "shift_kind": "graveyard"})  # type: ignore[arg-type]


def test_coverage_range_report(roster: Store) -> None:
    from astrovault import staffing

    staffing.set_staffing_requirement(
        roster, actor=ACTOR, site_code="cerro-alto", shift_kind="night", min_staff=2
    )
    make_shift(roster)  # op-1 night 2027-03-01 20:00 -> 03-02 04:00
    make_shift(roster, "shift-2", staff_code="op-2")  # op-2 same window
    report = staffing.coverage_range_report(
        roster,
        site_code="cerro-alto",
        from_date="2027-03-01",
        to_date="2027-03-03",
        shift_kind="night",
    )
    rows = report["rows"]  # type: ignore[assignment]
    assert [(row["date"], row["rostered_staff"], row["deficit"]) for row in rows] == [
        ("2027-03-01", 2, 0),
        ("2027-03-02", 2, 0),  # midnight-crossing shift covers both dates
        ("2027-03-03", 0, 2),
    ]
    assert report["understaffed_days"] == 1 and report["worst_deficit"] == 2
    assert report["understaffed"] is True
    all_kinds = staffing.coverage_range_report(
        roster, site_code="cerro-alto", from_date="2027-03-01", to_date="2027-03-01"
    )
    assert len(all_kinds["rows"]) == 5  # type: ignore[arg-type]
    with raises_code(ValidationError, "coverage_range_too_long", 2):
        staffing.coverage_range_report(
            roster, site_code="cerro-alto", from_date="2027-01-01", to_date="2027-03-31"
        )


def test_open_handover_digest(roster: Store) -> None:
    from astrovault import handover_items, handovers

    assert handovers.open_handover_digest(roster)["rows"] == []
    handovers.create_handover(
        roster,
        actor=ACTOR,
        code="ho-1",
        site_code="cerro-alto",
        outgoing_staff_code="op-1",
        incoming_staff_code="op-2",
        summary="Quiet night.",
    )
    handover_items.add_handover_item(
        roster, actor=ACTOR, handover_code="ho-1", text="Shutter fault", severity="critical"
    )
    handover_items.add_handover_item(
        roster, actor=ACTOR, handover_code="ho-1", text="Flats pending"
    )
    digest = handovers.open_handover_digest(roster, site_code="cerro-alto")
    assert digest["open_handovers"] == 1
    assert digest["unacknowledged_critical"] == 1
    row = digest["rows"][0]  # type: ignore[index]
    assert row["open_items"] == 2 and row["oldest_open_at"] is not None
    item_id = handover_items.list_handover_items(roster, "ho-1")[0][0]["id"]
    handover_items.acknowledge_handover_item(
        roster, actor=ACTOR, item_id=int(item_id), acknowledged_by="op-2"
    )
    assert handovers.open_handover_digest(roster)["unacknowledged_critical"] == 0


def test_nightlog_search_filters(roster: Store) -> None:
    from astrovault import nightlog

    def entry(text: str, log_date: str, category: str = "general") -> None:
        nightlog.add_entry(
            roster,
            actor=ACTOR,
            site_code="cerro-alto",
            author_staff_code="op-1",
            category=category,
            text=text,
            log_date=log_date,
        )

    entry("Seeing 0.8 arcsec, dome 50% open", "2027-03-01", "weather")
    entry("Shutter motor replaced", "2027-03-02", "maintenance")
    entry("Seeing degraded after midnight", "2027-03-03", "weather")
    rows, total = nightlog.list_entries(roster, text_query="Seeing")
    assert total == 2 and rows[0]["log_date"] == "2027-03-01"
    rows, total = nightlog.list_entries(roster, text_query="50%")
    assert total == 1  # percent matches literally, not as a wildcard
    rows, total = nightlog.list_entries(
        roster, from_date="2027-03-02", to_date="2027-03-03", category="weather"
    )
    assert total == 1 and "degraded" in rows[0]["text"]
    with raises_code(ValidationError, "invalid_date_range", 2):
        nightlog.list_entries(roster, from_date="2027-03-03", to_date="2027-03-01")


def test_available_staff(roster: Store) -> None:
    from tests.conftest import make_staff

    make_shift(roster)  # op-1 busy 2027-03-01 night
    make_staff(roster, "op-3", staff_role="operator", home_site_code="cerro-alto")
    staff.set_staff_status(roster, actor=ACTOR, code="op-3", status="on-leave")
    certify(roster, staff_code="op-2", issued_on="2027-01-01", expires_on="2027-12-31")
    window = {
        "site_code": "cerro-alto",
        "shift_kind": "night",
        "starts_at": "2027-03-01T20:00:00Z",
        "ends_at": "2027-03-02T04:00:00Z",
    }
    report = roster_reports.available_staff(roster, **window)  # type: ignore[arg-type]
    assert [row["staff_code"] for row in report["available"]] == ["op-2"]  # type: ignore[attr-defined]
    assert report["excluded_by_reason"] == {"shift_overlap": 1}
    certified = roster_reports.available_staff(
        roster,
        **window,
        required_certification="dome-operations",  # type: ignore[arg-type]
    )
    assert certified["available_count"] == 1  # op-2 holds it
    laser = roster_reports.available_staff(
        roster,
        **window,
        required_certification="laser-safety",  # type: ignore[arg-type]
    )
    assert laser["available_count"] == 0
    assert laser["excluded_by_reason"] == {"certification_missing": 2}  # type: ignore[index]
    operators = roster_reports.available_staff(
        roster,
        **window,
        staff_role="operator",  # type: ignore[arg-type]
    )
    assert operators["available_count"] == 0  # op-1 busy, op-3 on leave
    rest_window = {
        **window,
        "starts_at": "2027-03-02T08:00:00Z",
        "ends_at": "2027-03-02T12:00:00Z",
        "shift_kind": "day",
    }
    rested = roster_reports.available_staff(roster, **rest_window)  # type: ignore[arg-type]
    assert [row["staff_code"] for row in rested["available"]] == ["op-2"]  # type: ignore[attr-defined]
    assert rested["excluded_by_reason"] == {"shift_rest_violation": 1}
