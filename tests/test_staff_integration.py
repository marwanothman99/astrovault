"""Staff integration: run duty operator, incident assignment, metrics."""

from datetime import datetime, timedelta, timezone

import pytest

from astrovault import handovers, health, incidents, metrics, shifts, staff, staffing
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.runs import get_run, list_runs
from astrovault.safety_common import AssetScope
from astrovault.store import Store
from tests.conftest import ACTOR, make_shift, make_site, make_staff, raises_code
from tests.test_runs import book, seed_network


@pytest.fixture()
def network(store: Store) -> tuple[Store, int]:
    allocation_id = seed_network(store)  # site cerro-alto, tel-1, run window 20:00-23:00
    make_staff(store)
    make_staff(store, "op-2", email="op-2@example.org", staff_role="engineer")
    return store, allocation_id


def test_duty_operator_must_hold_covering_night_shift(
    network: tuple[Store, int],
) -> None:
    store, allocation_id = network
    with raises_code(NotFoundError, "staff_member_not_found", 1):
        book(store, allocation_id, duty_operator_code="ghost-1")
    with raises_code(ConflictError, "duty_operator_not_on_shift", 1):
        book(store, allocation_id, duty_operator_code="op-1")
    # A day shift, or a night shift that ends before the run does, is not cover.
    make_shift(
        store,
        "shift-day",
        shift_kind="day",
        starts_at="2027-03-01T08:00:00Z",
        ends_at="2027-03-01T16:00:00Z",
    )
    with raises_code(ConflictError, "duty_operator_not_on_shift", 1):
        book(store, allocation_id, duty_operator_code="op-1")
    shifts.set_shift_status(store, actor=ACTOR, code="shift-day", status="cancelled")
    make_shift(store, ends_at="2027-03-01T22:00:00Z")  # run ends 23:00
    with raises_code(ConflictError, "duty_operator_not_on_shift", 1):
        book(store, allocation_id, duty_operator_code="op-1")
    shifts.set_shift_status(store, actor=ACTOR, code="shift-1", status="cancelled")
    make_shift(store, "shift-night")  # 20:00 -> 04:00 covers the run exactly at start
    run = book(store, allocation_id, duty_operator_code="op-1")
    assert run["duty_operator_code"] == "op-1" and run["observer_code"] == "pi-1"
    assert get_run(store, "run-1")["duty_operator_code"] == "op-1"
    rows, total = list_runs(store, duty_operator_code="op-1")
    assert total == 1 and rows[0]["code"] == "run-1"
    _rows, total = list_runs(store, duty_operator_code="op-2")
    assert total == 0


def test_duty_operator_at_other_site_refused(network: tuple[Store, int]) -> None:
    store, allocation_id = network
    make_site(store, "other-site", name="Other")
    make_shift(store, site_code="other-site")
    with raises_code(ConflictError, "duty_operator_not_on_shift", 1) as caught:
        book(store, allocation_id, duty_operator_code="op-1")
    assert "cerro-alto" in str(caught.value)


def test_run_without_duty_operator_unchanged(network: tuple[Store, int]) -> None:
    store, allocation_id = network
    run = book(store, allocation_id)
    assert run["duty_operator_code"] is None


def test_incident_assignment_lifecycle(network: tuple[Store, int]) -> None:
    store, _allocation_id = network
    incident = incidents.create_incident(
        store,
        actor=ACTOR,
        code="inc-1",
        scope=AssetScope("site", "cerro-alto"),
        severity="major",
        title="Shutter fault",
        assigned_staff_code="op-1",
    )
    assert incident["assigned_staff_code"] == "op-1"
    rows, total = incidents.list_incidents(store, assigned_staff_code="op-1")
    assert total == 1 and rows[0]["code"] == "inc-1"
    reassigned = incidents.assign_incident(store, actor=ACTOR, code="inc-1", staff_code="op-2")
    assert reassigned["assigned_staff_code"] == "op-2"
    cleared = incidents.assign_incident(store, actor=ACTOR, code="inc-1", clear=True)
    assert cleared["assigned_staff_code"] is None
    with raises_code(ValidationError, "assignment_required", 2):
        incidents.assign_incident(store, actor=ACTOR, code="inc-1")
    with raises_code(ValidationError, "ambiguous_assignment", 2):
        incidents.assign_incident(store, actor=ACTOR, code="inc-1", staff_code="op-1", clear=True)
    with raises_code(NotFoundError, "staff_member_not_found", 1):
        incidents.assign_incident(store, actor=ACTOR, code="inc-1", staff_code="ghost-1")
    staff.set_staff_status(store, actor=ACTOR, code="op-2", status="on-leave")
    with raises_code(ConflictError, "staff_not_active", 1):
        incidents.assign_incident(store, actor=ACTOR, code="inc-1", staff_code="op-2")
    incidents.set_incident_status(
        store, actor=ACTOR, code="inc-1", status="resolved", resolution="Fixed"
    )
    with raises_code(StateError, "incident_not_assignable", 1):
        incidents.assign_incident(store, actor=ACTOR, code="inc-1", staff_code="op-1")


def test_metrics_and_health_staffing_counts(store: Store) -> None:
    make_site(store)
    make_staff(store, min_rest_minutes=0)
    make_staff(store, "op-2", email="op-2@example.org", min_rest_minutes=0)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    stamp = lambda moment: moment.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    make_shift(
        store,
        "shift-now",
        shift_kind="on-call",
        starts_at=stamp(now - timedelta(hours=1)),
        ends_at=stamp(now + timedelta(hours=1)),
    )
    shifts.set_shift_status(store, actor=ACTOR, code="shift-now", status="active")
    handovers.create_handover(
        store,
        actor=ACTOR,
        code="ho-1",
        site_code="cerro-alto",
        outgoing_staff_code="op-1",
        incoming_staff_code="op-2",
        summary="All quiet",
    )
    staffing.set_staffing_requirement(
        store, actor=ACTOR, site_code="cerro-alto", shift_kind="night", min_staff=1
    )
    result = metrics.metrics(store)
    assert result["by_status"]["staff_member"] == {"active": 2}  # type: ignore[index]
    assert result["by_status"]["shift"] == {"active": 1}  # type: ignore[index]
    assert result["staffing"] == {
        "active_shifts": 1,
        "open_handovers": 1,
        "pending_swaps": 0,
        "on_call_now": 1,
        "understaffed_sites_today": 1,  # night minimum unmet today
    }
    report = health.health(store)
    assert report["staffing"] == result["staffing"]
    assert report["counts"]["staff_members"] == 2  # type: ignore[index]
    assert report["counts"]["handovers"] == 1  # type: ignore[index]
    assert report["counts"]["night_log_entries"] == 0  # type: ignore[index]
    assert report["schema_version"] == 9


def test_migration_9_upgrades_schema_8_database(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A schema-8 database gains staff tables; old rows keep null links."""
    import astrovault.store as store_module
    from astrovault.schema import LATEST_VERSION, MIGRATIONS

    path = tmp_path / "v08.db"
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS[:8])
    monkeypatch.setattr(store_module, "LATEST_VERSION", 8)
    with Store(path) as store:
        store.conn.execute(
            "INSERT INTO sites(code, name, latitude_deg, longitude_deg, elevation_m, "
            "status, created_at, updated_at) VALUES "
            "('cerro-alto', 'Cerro Alto', -30.2, -70.7, 2200, 'active', 't', 't')"
        )
        store.conn.execute(
            "INSERT INTO incidents(code, scope_type, scope_code, severity, status, title, "
            "reported_by, occurred_at, created_at, updated_at) VALUES "
            "('inc-1', 'site', 'cerro-alto', 'minor', 'open', 'Old fault', 'ops', "
            "'2027-03-01T00:00:00Z', 't', 't')"
        )
        assert store.schema_version() == 8
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS)
    monkeypatch.setattr(store_module, "LATEST_VERSION", LATEST_VERSION)
    with Store(path) as store:
        assert store.schema_version() == 9 == LATEST_VERSION
        tables = {
            row["name"]
            for row in store.query("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert {
            "staff_members",
            "staff_certifications",
            "shifts",
            "site_staffing_requirements",
            "swap_requests",
            "handovers",
            "handover_items",
            "night_log_entries",
        } <= tables
        incident = incidents.get_incident(store, "inc-1")
        assert incident["assigned_staff_code"] is None
        columns = {row["name"] for row in store.query("PRAGMA table_info(observing_runs)")}
        assert "duty_operator_code" in columns


def test_staff_members_travel_in_portability_bundle(store: Store, tmp_path) -> None:  # type: ignore[no-untyped-def]
    """Staff registry exports/imports; operational shifts stay behind."""
    import json

    from astrovault.portability_export import build_bundle
    from astrovault.portability_import import import_data
    from astrovault.portability_specs import ENTITIES

    make_site(store)
    make_staff(store, home_site_code="cerro-alto", max_shift_minutes=600)
    make_staff(store, "op-2", email="op-2@example.org", staff_role="manager")
    staff.set_staff_status(store, actor=ACTOR, code="op-2", status="on-leave")
    bundle = build_bundle(store, ENTITIES)
    assert bundle["counts"]["staff_members"] == 2  # type: ignore[index]
    assert "shifts" not in bundle["entities"]  # type: ignore[operator]
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps(bundle))
    with Store(tmp_path / "fresh.db") as fresh:
        report, _kind, code = import_data(fresh, actor=ACTOR, path=str(path))
        assert code == 0, report
        assert report["failures"] == [], report
        member = staff.get_staff_member(fresh, "op-1")
        assert member["home_site_code"] == "cerro-alto"
        assert member["max_shift_minutes"] == 600 and member["min_rest_minutes"] == 480
        assert staff.get_staff_member(fresh, "op-2")["status"] == "on-leave"
