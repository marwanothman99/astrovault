import pytest

from astrovault import errors
from astrovault import incidents as incidents_module
from astrovault.incidents import (
    create_incident,
    escalate_incident,
    get_incident,
    list_incidents,
    set_incident_status,
)
from astrovault.interlocks import get_interlock
from astrovault.maintenance import get_maintenance_window
from astrovault.registry_common import Page
from astrovault.safety_common import AssetScope
from astrovault.store import Store
from tests.conftest import ACTOR, with_scope_override
from tests.test_maintenance import make_window, seed_assets


def report(store: Store, code: str = "inc-1", **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "scope": AssetScope("telescope", "tel-1"),
        "severity": "major",
        "title": "Drive encoder fault",
        "occurred_at": "2027-03-01T21:15:00Z",
    }
    kwargs = with_scope_override(kwargs, overrides)
    return create_incident(store, **kwargs)  # type: ignore[arg-type]


def test_incident_lifecycle_and_resolution(store: Store) -> None:
    seed_assets(store)
    incident = report(store)
    assert incident["status"] == "open" and incident["reported_by"] == ACTOR
    assert incident["operator_action_required"] is False
    with pytest.raises(errors.ValidationError) as caught:
        set_incident_status(store, actor=ACTOR, code="inc-1", status="resolved")
    assert caught.value.code == "resolution_required"
    set_incident_status(store, actor=ACTOR, code="inc-1", status="investigating")
    resolved = set_incident_status(
        store, actor=ACTOR, code="inc-1", status="resolved", resolution="Encoder reseated"
    )
    assert resolved["resolved_at"] is not None and resolved["resolution"] == "Encoder reseated"
    reopened = set_incident_status(store, actor=ACTOR, code="inc-1", status="investigating")
    assert reopened["resolved_at"] is None and reopened["resolution"] == ""
    set_incident_status(
        store, actor=ACTOR, code="inc-1", status="resolved", resolution="Encoder replaced"
    )
    closed = set_incident_status(store, actor=ACTOR, code="inc-1", status="closed")
    assert closed["status"] == "closed"
    with pytest.raises(errors.StateError):
        set_incident_status(store, actor=ACTOR, code="inc-1", status="investigating")
    rows, total = list_incidents(store, severity="major", page=Page(status="closed"))
    assert total == 1 and rows[0]["code"] == "inc-1"


def test_critical_incident_flags_without_auto_status_change(store: Store) -> None:
    seed_assets(store)
    incident = report(store, severity="critical", title="Mirror cell alarm")
    assert incident["operator_action_required"] is True
    assert "escalate" in incident["suggested_action"]
    from astrovault.telescopes import get_telescope

    # No silent status change: the telescope stays operational until an
    # operator escalates or takes it offline explicitly.
    assert get_telescope(store, "tel-1")["status"] == "operational"
    with pytest.raises(errors.ValidationError):
        report(store, "inc-2", severity="catastrophic")
    with pytest.raises(errors.NotFoundError):
        report(store, "inc-3", scope_type="site", scope_code="tel-1")


def test_incident_links_must_cover_scope(store: Store) -> None:
    from tests.test_runs import book, seed_network

    allocation_id = seed_network(store)
    book(store, allocation_id)
    make_window(store, "tel-work")
    linked = report(store, maintenance_window_code="tel-work", run_code="run-1")
    assert linked["run_code"] == "run-1"
    make_window(store, "cam-work", scope_type="instrument", scope_code="cam-1")
    with pytest.raises(errors.ConflictError) as caught:
        report(store, "inc-2", maintenance_window_code="cam-work")
    assert caught.value.code == "incident_link_scope_mismatch"
    with pytest.raises(errors.ConflictError):
        report(
            store,
            "inc-3",
            scope_type="instrument",
            scope_code="cam-1",
            maintenance_window_code="tel-work",
        )
    site_linked = report(
        store, "inc-4", scope_type="site", scope_code="cerro-alto", run_code="run-1"
    )
    assert site_linked["scope_type"] == "site"


def escalate(store: Store, **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": "inc-1",
        "interlock_code": "inc-1-hold",
        "window_code": "inc-1-emergency",
        "window_starts_at": "2027-03-01T22:00:00Z",
        "window_ends_at": "2027-03-03T22:00:00Z",
    }
    kwargs.update(overrides)
    return escalate_incident(store, **kwargs)  # type: ignore[arg-type]


def test_escalate_is_atomic(store: Store) -> None:
    seed_assets(store)
    report(store, severity="critical")
    result = escalate(store)
    incident = result["incident"]
    assert isinstance(incident, dict)
    assert incident["status"] == "investigating"
    assert incident["maintenance_window_code"] == "inc-1-emergency"
    interlock = result["interlock"]
    assert isinstance(interlock, dict)
    assert interlock["interlock_type"] == "manual-hold" and interlock["status"] == "engaged"
    window = result["maintenance_window"]
    assert isinstance(window, dict)
    assert window["kind"] == "emergency" and window["status"] == "active"
    assert window["blocks_scheduling"] is True
    actions = [row["action"] for row in store.query("SELECT action FROM audit_log ORDER BY id")]
    assert actions[-3:] == ["interlock.engage", "maintenance.create", "incident.escalate"]


def test_escalate_rolls_back_on_window_conflict(store: Store) -> None:
    seed_assets(store)
    report(store, severity="critical")
    make_window(
        store, "existing-work", starts_at="2027-03-02T08:00:00Z", ends_at="2027-03-02T16:00:00Z"
    )
    with pytest.raises(errors.ConflictError) as caught:
        escalate(store)
    assert caught.value.code == "maintenance_window_overlap"
    # The interlock engaged earlier in the transaction is rolled back too.
    with pytest.raises(errors.NotFoundError):
        get_interlock(store, "inc-1-hold")
    incident = get_incident(store, "inc-1")
    assert incident["status"] == "open" and incident["maintenance_window_code"] is None
    assert (
        store.query_one("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'incident.escalate'")[
            "n"
        ]
        == 0
    )


def test_escalate_rolls_back_on_injected_failure(store: Store, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    seed_assets(store)
    report(store, severity="critical")

    def explode(*args: object, **kwargs: object) -> None:
        raise RuntimeError("injected failure after interlock insert")

    monkeypatch.setattr(incidents_module, "insert_maintenance_window", explode)
    with pytest.raises(RuntimeError):
        escalate(store)
    with pytest.raises(errors.NotFoundError):
        get_interlock(store, "inc-1-hold")
    with pytest.raises(errors.NotFoundError):
        get_maintenance_window(store, "inc-1-emergency")
    assert get_incident(store, "inc-1")["status"] == "open"


def test_escalate_refuses_resolved_incident(store: Store) -> None:
    seed_assets(store)
    report(store)
    set_incident_status(
        store, actor=ACTOR, code="inc-1", status="resolved", resolution="Transient fault"
    )
    with pytest.raises(errors.StateError) as caught:
        escalate(store)
    assert caught.value.code == "incident_not_escalatable"
