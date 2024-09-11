"""Certification matrix, roster calendar, and the site brief."""

from astrovault import handover_items, handovers, nightlog, operations_brief, staffing
from astrovault.errors import ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, make_shift, make_staff, raises_code
from tests.test_staff import certify


def test_certification_matrix_pivot(roster: Store) -> None:
    certify(roster, issued_on="2026-01-01", expires_on="2026-12-31")
    certify(roster, issued_on="2027-01-01", expires_on="2027-12-31")  # renewal wins
    certify(
        roster,
        staff_code="op-2",
        certification="laser-safety",
        issued_on="2025-06-01",
        expires_on="2027-02-01",
    )
    make_staff(roster, "op-3", staff_role="technician")
    from astrovault import staff

    staff.set_staff_status(roster, actor=ACTOR, code="op-3", status="departed")
    matrix = operations_brief.certification_matrix(roster, as_of="2027-03-01")
    rows = {row["staff_code"]: row for row in matrix["rows"]}  # type: ignore[attr-defined]
    assert set(rows) == {"op-1", "op-2"}  # departed absent
    assert rows["op-1"]["certifications"]["dome-operations"]["status"] == "valid"
    assert rows["op-1"]["certifications"]["cryogenics"]["status"] == "missing"
    assert rows["op-1"]["valid_count"] == 1 and rows["op-1"]["expired_count"] == 0
    assert rows["op-2"]["certifications"]["laser-safety"]["status"] == "expired"
    assert rows["op-2"]["certifications"]["laser-safety"]["days_until_expiry"] == -28
    assert matrix["members_with_expired"] == 1 and matrix["total"] == 2
    engineers = operations_brief.certification_matrix(
        roster, as_of="2027-03-01", staff_role="engineer"
    )
    assert [row["staff_code"] for row in engineers["rows"]] == ["op-2"]  # type: ignore[attr-defined]


def test_roster_calendar_icalendar(roster: Store) -> None:
    make_shift(roster, notes="Bring keys; check dome, then flats")
    make_shift(
        roster,
        "shift-2",
        staff_code="op-2",
        shift_kind="on-call",
        starts_at="2027-03-05T00:00:00Z",
        ends_at="2027-03-05T12:00:00Z",
    )
    make_shift(
        roster,
        "shift-3",
        shift_kind="day",
        starts_at="2027-03-10T08:00:00Z",
        ends_at="2027-03-10T12:00:00Z",
    )
    from astrovault import shifts

    shifts.set_shift_status(roster, actor=ACTOR, code="shift-3", status="cancelled")
    result = operations_brief.roster_calendar(
        roster, from_date="2027-03-01", to_date="2027-03-31", site_code="cerro-alto"
    )
    calendar = str(result["calendar"])
    assert result["event_count"] == 2  # cancelled shift omitted
    assert calendar.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n")
    assert "UID:shift-1@astrovault" in calendar
    assert "DTSTART:20270301T200000Z" in calendar
    assert "DTEND:20270302T040000Z" in calendar
    assert "SUMMARY:night shift: Olive Operator (op-1) at cerro-alto" in calendar
    assert "Bring keys\\; check dome\\, then flats" in calendar.replace("\r\n ", "")
    assert calendar.count("BEGIN:VEVENT") == calendar.count("END:VEVENT") == 2
    assert calendar.endswith("END:VCALENDAR\r\n")
    only_op2 = operations_brief.roster_calendar(
        roster, from_date="2027-03-01", to_date="2027-03-31", staff_code="op-2"
    )
    assert only_op2["event_count"] == 1 and "shift-1" not in str(only_op2["calendar"])
    with raises_code(ValidationError, "calendar_range_too_long", 2):
        operations_brief.roster_calendar(roster, from_date="2027-01-01", to_date="2028-06-01")


def test_site_brief_attention(roster: Store) -> None:
    staffing.set_staffing_requirement(
        roster, actor=ACTOR, site_code="cerro-alto", shift_kind="night", min_staff=1
    )
    make_shift(roster)  # night covered 2027-03-01
    make_shift(
        roster,
        "shift-2",
        staff_code="op-2",
        shift_kind="on-call",
        starts_at="2027-03-01T06:00:00Z",
        ends_at="2027-03-01T18:00:00Z",
    )
    handover = {
        "actor": ACTOR,
        "code": "ho-1",
        "site_code": "cerro-alto",
        "outgoing_staff_code": "op-1",
        "incoming_staff_code": "op-2",
        "summary": "Shutter stiff.",
    }
    handovers.create_handover(roster, **handover)  # type: ignore[arg-type]
    handover_items.add_handover_item(
        roster, actor=ACTOR, handover_code="ho-1", text="Shutter fault", severity="critical"
    )
    nightlog.add_entry(
        roster,
        actor=ACTOR,
        site_code="cerro-alto",
        author_staff_code="op-1",
        category="weather",
        text="Seeing 0.8 arcsec",
        log_date="2027-03-01",
    )
    brief = operations_brief.site_brief(roster, site_code="cerro-alto", on_date="2027-03-01")
    assert brief["coverage"]["understaffed"] is False  # type: ignore[index]
    assert brief["on_call"]["covered"] is True  # type: ignore[index]
    assert brief["unacknowledged_critical"] == 1
    assert brief["needs_attention"] is True  # unseen critical item
    assert brief["night_log_total"] == 1
    assert brief["pending_swaps"] == 0
    quiet = operations_brief.site_brief(roster, site_code="cerro-alto", on_date="2027-03-05")
    assert quiet["coverage"]["understaffed"] is True  # type: ignore[index]
    assert quiet["on_call"]["covered"] is False  # type: ignore[index]
    assert quiet["needs_attention"] is True


def test_site_brief_expiring_for_based_staff(roster: Store) -> None:
    from tests.conftest import make_staff

    make_staff(roster, "op-9", staff_role="technician", home_site_code="cerro-alto")
    certify(
        roster,
        staff_code="op-9",
        certification="electrical",
        issued_on="2026-03-15",
        expires_on="2027-03-20",
    )
    certify(
        roster,
        staff_code="op-1",
        certification="electrical",
        issued_on="2026-03-15",
        expires_on="2027-03-20",
    )
    brief = operations_brief.site_brief(roster, site_code="cerro-alto", on_date="2027-03-01")
    expiring = brief["expiring_certifications"]  # type: ignore[assignment]
    assert [row["staff_code"] for row in expiring] == ["op-9"]  # op-1 not based here
    assert expiring[0]["days_until_expiry"] == 19


def test_matrix_empty_and_calendar_guards(store: Store) -> None:
    matrix = operations_brief.certification_matrix(store, as_of="2027-03-01")
    assert matrix["rows"] == [] and matrix["total"] == 0
    with raises_code(ValidationError, "invalid_date_range", 2):
        operations_brief.roster_calendar(store, from_date="", to_date="2027-03-01")


def test_calendar_required_certification_detail(roster: Store) -> None:
    certify(roster, issued_on="2027-01-01", expires_on="2027-12-31")
    make_shift(roster, required_certification="dome-operations")
    result = operations_brief.roster_calendar(roster, from_date="2027-03-01", to_date="2027-03-01")
    assert "requires dome-operations" in str(result["calendar"]).replace("\r\n ", "")
