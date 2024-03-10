import pytest

from astrovault.audit import list_audit
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.instruments import (
    create_instrument,
    list_instruments,
    set_instrument_maintenance,
    unmount_instrument,
)
from astrovault.people import (
    create_institution,
    create_investigator,
    get_institution,
    get_investigator,
    list_institutions,
    set_institution_status,
    set_investigator_status,
)
from astrovault.registry_common import Page
from astrovault.sites import get_site
from astrovault.store import Store
from astrovault.telescopes import get_telescope, list_telescopes
from tests.conftest import ACTOR, raises_code
from tests.test_registry import seed_telescope


def test_institution_lifecycle(store: Store) -> None:
    create_institution(
        store,
        actor=ACTOR,
        code="inst-a",
        name="Institute A",
        country="Exampleland",
        contact_email="office@example.org",
    )
    assert get_institution(store, "inst-a")["status"] == "active"
    rows, total = list_institutions(store, Page(search="Institute"))
    assert total == 1 and rows[0]["code"] == "inst-a"
    with pytest.raises(StateError):
        set_institution_status(store, actor=ACTOR, code="inst-a", status="active")
    set_institution_status(store, actor=ACTOR, code="inst-a", status="suspended")
    with pytest.raises(ConflictError):
        create_investigator(
            store,
            actor=ACTOR,
            code="inv-1",
            institution_code="inst-a",
            full_name="Ivy",
            email="ivy@example.org",
        )
    set_institution_status(store, actor=ACTOR, code="inst-a", status="closed")
    with pytest.raises(StateError):
        set_institution_status(store, actor=ACTOR, code="inst-a", status="active")


def test_investigator_lifecycle(store: Store) -> None:
    create_institution(store, actor=ACTOR, code="inst-b", name="Institute B")
    create_investigator(
        store,
        actor=ACTOR,
        code="inv-9",
        institution_code="inst-b",
        full_name="Nia Nine",
        email="nia@example.org",
        role="student",
    )
    assert get_investigator(store, "inv-9")["role"] == "student"
    suspended = set_investigator_status(store, actor=ACTOR, code="inv-9", status="suspended")
    assert suspended["status"] == "suspended"
    with pytest.raises(StateError):
        set_investigator_status(store, actor=ACTOR, code="inv-9", status="suspended")
    with pytest.raises(ValidationError):
        set_investigator_status(store, actor=ACTOR, code="inv-9", status="bogus")


def test_audit_listing_and_filters(store: Store) -> None:
    seed_telescope(store)
    rows, total = list_audit(store)
    assert total == 2
    assert rows[0]["action"] == "telescope.create"
    assert rows[0]["detail"] == {"site": "cerro-alto", "hourly_rate_cents": 0}
    rows, total = list_audit(store, entity="site", entity_id="cerro-alto")
    assert total == 1 and rows[0]["actor"] == ACTOR
    rows, total = list_audit(store, actor="nobody")
    assert total == 0 and rows == []
    rows, total = list_audit(store, limit=1, offset=1)
    assert total == 2 and len(rows) == 1


def test_getters_and_filtered_lists(store: Store) -> None:
    seed_telescope(store)
    assert get_site(store, "cerro-alto")["name"] == "Cerro Alto"
    assert get_telescope(store, "tel-1")["aperture_m"] == 2.2
    rows, total = list_telescopes(store, site_code="cerro-alto", page=Page(status="operational"))
    assert total == 1
    rows, total = list_telescopes(store, site_code="elsewhere")
    assert total == 0
    create_instrument(store, actor=ACTOR, code="spec-1", name="Spectrograph", kind="spectrograph")
    rows, total = list_instruments(store, page=Page(status="available", search="Spectro"))
    assert total == 1 and rows[0]["code"] == "spec-1"
    with pytest.raises(StateError):
        unmount_instrument(store, actor=ACTOR, code="spec-1")
    set_instrument_maintenance(store, actor=ACTOR, code="spec-1", in_maintenance=True)
    back = set_instrument_maintenance(store, actor=ACTOR, code="spec-1", in_maintenance=False)
    assert back["status"] == "available"


def test_investigator_email_race_maps_to_conflict(store: Store, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    create_institution(store, actor=ACTOR, code="inst-c", name="Institute C")
    create_investigator(
        store,
        actor=ACTOR,
        code="inv-a",
        institution_code="inst-c",
        full_name="Ann A",
        email="ann@example.org",
    )
    # Simulate the losing side of the race: the duplicate-email pre-check
    # sees nothing (the winner has not committed yet), so the UNIQUE
    # constraint fires at insert time and must surface as email_taken.
    original = store.query_one

    def blind_to_email(sql, params=()):  # type: ignore[no-untyped-def]
        if "WHERE email" in sql:
            return None
        return original(sql, params)

    monkeypatch.setattr(store, "query_one", blind_to_email)
    with raises_code(ConflictError, "email_taken"):
        create_investigator(
            store,
            actor=ACTOR,
            code="inv-b",
            institution_code="inst-c",
            full_name="Ann B",
            email="ann@example.org",
        )


def test_audit_since_until_bounds(store: Store) -> None:
    create_institution(store, actor=ACTOR, code="inst-t", name="Timed")
    rows, total = list_audit(store, since="2000-01-01T00:00:00Z", until="2999-01-01")
    assert total == 1 and rows[0]["entity_id"] == "inst-t"
    _rows, total = list_audit(store, until="2000-01-01T00:00:00Z")
    assert total == 0
    _rows, total = list_audit(store, since="2999-01-01T00:00:00Z")
    assert total == 0
    with raises_code(ValidationError, "invalid_datetime", 2):
        list_audit(store, since="yesterday-ish")
