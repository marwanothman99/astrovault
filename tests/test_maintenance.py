import pytest

from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.instruments import create_instrument, mount_instrument
from astrovault.maintenance import (
    create_maintenance_window,
    get_maintenance_window,
    list_maintenance_windows,
    set_maintenance_status,
)
from astrovault.maintenance_reports import maintenance_due, set_maintenance_interval
from astrovault.registry_common import Page
from astrovault.safety_common import AssetScope
from astrovault.store import Store
from tests.conftest import ACTOR, with_scope_override
from tests.test_proposals import seed_people
from tests.test_registry import seed_telescope

DAY = "2027-03-10"


def seed_assets(store: Store) -> None:
    """Site cerro-alto, telescope tel-1, mounted cam-1, and investigators."""
    seed_telescope(store)
    create_instrument(store, actor=ACTOR, code="cam-1", name="Camera", kind="imager")
    mount_instrument(store, actor=ACTOR, code="cam-1", telescope_code="tel-1")
    seed_people(store)


def make_window(store: Store, code: str = "maint-1", **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "scope": AssetScope("telescope", "tel-1"),
        "kind": "preventive",
        "starts_at": f"{DAY}T08:00:00Z",
        "ends_at": f"{DAY}T16:00:00Z",
    }
    kwargs = with_scope_override(kwargs, overrides)
    return create_maintenance_window(store, **kwargs)  # type: ignore[arg-type]


def test_window_creation_scope_and_listing(store: Store) -> None:
    seed_assets(store)
    window = make_window(store, description="Mirror wash", assigned_to="pi-1")
    assert window["status"] == "planned"
    assert window["blocks_scheduling"] is True
    assert window["affected_run_codes"] == []
    assert get_maintenance_window(store, "maint-1")["assigned_to"] == "pi-1"
    make_window(
        store,
        "site-work",
        scope_type="site",
        scope_code="cerro-alto",
        kind="inspection",
        blocks_scheduling=False,
    )
    rows, total = list_maintenance_windows(store, scope_type="site")
    assert total == 1 and rows[0]["blocks_scheduling"] is False
    rows, total = list_maintenance_windows(store, kind="preventive", page=Page(search="Mirror"))
    assert total == 1 and rows[0]["code"] == "maint-1"
    # The scope code is validated against the right registry table.
    with pytest.raises(NotFoundError) as caught:
        make_window(store, "bad-scope", scope_type="site", scope_code="tel-1")
    assert caught.value.code == "site_not_found"
    with pytest.raises(ValidationError):
        make_window(store, "bad-kind", kind="routine")
    with pytest.raises(NotFoundError) as caught:
        make_window(
            store,
            "bad-assignee",
            assigned_to="ghost-1",
            starts_at=f"{DAY}T20:00:00Z",
            ends_at=f"{DAY}T21:00:00Z",
        )
    assert caught.value.code == "investigator_not_found"
    with pytest.raises(ConflictError) as caught:
        make_window(store)
    assert caught.value.code == "maintenance_window_exists"


def test_window_overlap_conflicts_and_frees(store: Store) -> None:
    seed_assets(store)
    make_window(store)
    with pytest.raises(ConflictError) as caught:
        make_window(store, "clash", starts_at=f"{DAY}T15:00:00Z", ends_at=f"{DAY}T18:00:00Z")
    assert caught.value.code == "maintenance_window_overlap"
    assert "maint-1" in caught.value.message  # names the clashing window
    # Adjacency is fine, and another asset may overlap freely.
    make_window(store, "adjacent", starts_at=f"{DAY}T16:00:00Z", ends_at=f"{DAY}T18:00:00Z")
    make_window(store, "camera-work", scope_type="instrument", scope_code="cam-1")
    # Cancelling frees the slot; completing frees it too.
    set_maintenance_status(store, actor=ACTOR, code="adjacent", status="cancelled")
    make_window(store, "replacement", starts_at=f"{DAY}T16:00:00Z", ends_at=f"{DAY}T18:00:00Z")
    set_maintenance_status(store, actor=ACTOR, code="maint-1", status="active")
    done = set_maintenance_status(store, actor=ACTOR, code="maint-1", status="completed")
    assert done["completed_at"] is not None
    make_window(store, "after-done", starts_at=f"{DAY}T10:00:00Z", ends_at=f"{DAY}T12:00:00Z")
    with pytest.raises(StateError):
        set_maintenance_status(store, actor=ACTOR, code="maint-1", status="active")
    with pytest.raises(StateError):  # planned cannot skip straight to completed
        set_maintenance_status(store, actor=ACTOR, code="after-done", status="completed")


def test_window_reports_affected_runs_without_cancelling(store: Store) -> None:
    from tests.test_runs import book, seed_network

    allocation_id = seed_network(store)
    book(store, allocation_id)  # run-1, 2027-03-01 20:00-23:00 on tel-1/cam-1
    window = make_window(
        store,
        "site-closure",
        scope_type="site",
        scope_code="cerro-alto",
        kind="emergency",
        starts_at="2027-03-01T18:00:00Z",
        ends_at="2027-03-02T06:00:00Z",
    )
    assert window["affected_run_codes"] == ["run-1"]  # site scope covers its telescopes
    assert window["affected_runs"][0]["status"] == "scheduled"  # reported, not cancelled
    quiet = make_window(
        store,
        "quiet-work",
        scope_type="instrument",
        scope_code="cam-1",
        starts_at="2027-03-01T21:00:00Z",
        ends_at="2027-03-01T22:00:00Z",
        blocks_scheduling=False,
    )
    assert quiet["affected_run_codes"] == []  # non-blocking windows report nothing


def complete_preventive(
    store: Store, code: str, scope_type: str, scope_code: str, starts: str, ends: str
) -> None:
    make_window(
        store, code, scope_type=scope_type, scope_code=scope_code, starts_at=starts, ends_at=ends
    )
    set_maintenance_status(store, actor=ACTOR, code=code, status="active")
    set_maintenance_status(store, actor=ACTOR, code=code, status="completed")


def test_maintenance_due_report(store: Store) -> None:
    seed_assets(store)
    report = maintenance_due(store, as_of="2026-07-02T00:00:00Z")
    assert report["checked_assets"] == 3
    assert report["overdue_count"] == 3  # nothing has ever been maintained
    overdue = report["overdue"]
    assert isinstance(overdue, list)
    assert all(row["last_preventive_ends_at"] is None for row in overdue)
    # Telescope maintained 182 days ago: overdue at the 180-day default.
    complete_preventive(
        store, "tel-service", "telescope", "tel-1", "2025-12-31T08:00:00Z", "2026-01-01T00:00:00Z"
    )
    # Camera maintained 31 days ago: comfortably inside its interval.
    complete_preventive(
        store, "cam-service", "instrument", "cam-1", "2026-05-31T08:00:00Z", "2026-06-01T00:00:00Z"
    )
    report = maintenance_due(store, as_of="2026-07-02T00:00:00Z")
    overdue = report["overdue"]
    assert isinstance(overdue, list)
    by_code = {row["scope_code"]: row for row in overdue}
    assert set(by_code) == {"cerro-alto", "tel-1"}
    assert by_code["tel-1"]["days_since"] == 182
    assert by_code["tel-1"]["interval_days"] == 180
    assert by_code["tel-1"]["due_on"] == "2026-06-30"
    # A per-asset interval clears the telescope; an override re-flags all.
    set_maintenance_interval(
        store, actor=ACTOR, scope=AssetScope("telescope", "tel-1"), interval_days=400
    )
    report = maintenance_due(store, as_of="2026-07-02T00:00:00Z")
    assert report["overdue_count"] == 1  # only the never-maintained site
    report = maintenance_due(store, as_of="2026-07-02T00:00:00Z", interval_days=10)
    assert report["overdue_count"] == 3
    with pytest.raises(NotFoundError):
        set_maintenance_interval(
            store, actor=ACTOR, scope=AssetScope("site", "tel-1"), interval_days=30
        )
    with pytest.raises(ValidationError):
        maintenance_due(store, interval_days=0)
