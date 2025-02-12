import pytest

from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.instruments import (
    create_instrument,
    mount_instrument,
    set_instrument_maintenance,
    unmount_instrument,
)
from astrovault.people import create_institution, create_investigator, list_investigators
from astrovault.registry_common import Page
from astrovault.sites import create_site, list_sites, set_site_status
from astrovault.store import Store
from astrovault.telescopes import create_telescope, set_telescope_status
from tests.conftest import ACTOR, make_site, make_telescope, raises_code


def seed_site(store: Store) -> None:
    make_site(store)


def seed_telescope(store: Store, *, hourly_rate: str | None = None) -> None:
    seed_site(store)
    make_telescope(store, hourly_rate=hourly_rate)


def test_site_validation_and_duplicate(store: Store) -> None:
    seed_site(store)
    with pytest.raises(ConflictError):
        seed_site(store)
    with pytest.raises(ValidationError):
        create_site(
            store,
            actor=ACTOR,
            code="bad-lat",
            name="X",
            latitude_deg=91.0,
            longitude_deg=0.0,
            elevation_m=0.0,
        )
    rows, total = list_sites(store, Page(search="Cerro"))
    assert total == 1 and rows[0]["code"] == "cerro-alto"
    rows, total = list_sites(store, Page(search="%"))
    assert total == 0  # LIKE wildcards are escaped, not patterns


def test_site_decommission_blocked_by_live_telescope(store: Store, telescope_store: Store) -> None:
    with raises_code(ConflictError, "site_has_live_telescopes"):
        set_site_status(store, actor=ACTOR, code="cerro-alto", status="decommissioned")
    set_telescope_status(store, actor=ACTOR, code="tel-1", status="decommissioned")
    site = set_site_status(store, actor=ACTOR, code="cerro-alto", status="decommissioned")
    assert site["status"] == "decommissioned"
    with pytest.raises(StateError):
        set_site_status(store, actor=ACTOR, code="cerro-alto", status="active")


def test_telescope_requires_known_site(store: Store) -> None:
    with pytest.raises(NotFoundError):
        create_telescope(
            store,
            actor=ACTOR,
            code="tel-x",
            site_code="nowhere",
            name="X",
            aperture_m=1.0,
            focal_ratio=8.0,
            mount_type="fork",
        )


def test_instrument_mount_lifecycle(store: Store, telescope_store: Store) -> None:
    create_telescope(
        store,
        actor=ACTOR,
        code="tel-2",
        site_code="cerro-alto",
        name="Reflector Two",
        aperture_m=1.0,
        focal_ratio=6.0,
        mount_type="fork",
    )
    create_instrument(
        store,
        actor=ACTOR,
        code="cam-1",
        name="Camera One",
        kind="imager",
        detector="CCD 4k",
        pixel_scale_arcsec=0.25,
    )
    mounted = mount_instrument(store, actor=ACTOR, code="cam-1", telescope_code="tel-1")
    assert mounted["status"] == "mounted"
    with raises_code(ConflictError, "instrument_already_mounted"):
        mount_instrument(store, actor=ACTOR, code="cam-1", telescope_code="tel-2")
    with pytest.raises(ConflictError):
        set_telescope_status(store, actor=ACTOR, code="tel-1", status="decommissioned")
    unmount_instrument(store, actor=ACTOR, code="cam-1")
    set_instrument_maintenance(store, actor=ACTOR, code="cam-1", in_maintenance=True)
    with pytest.raises(StateError):
        mount_instrument(store, actor=ACTOR, code="cam-1", telescope_code="tel-1")


def test_investigator_email_unique_and_institution_active(store: Store) -> None:
    create_institution(store, actor=ACTOR, code="astro-inst", name="Astronomy Institute")
    create_investigator(
        store,
        actor=ACTOR,
        code="pi-1",
        institution_code="astro-inst",
        full_name="Pat Investigator",
        email="pat@example.org",
        role="principal-investigator",
    )
    with raises_code(ConflictError, "email_taken"):
        create_investigator(
            store,
            actor=ACTOR,
            code="pi-2",
            institution_code="astro-inst",
            full_name="Other",
            email="pat@example.org",
        )
    rows, total = list_investigators(store, institution_code="astro-inst")
    assert total == 1 and rows[0]["code"] == "pi-1"


def test_mutations_are_audited(store: Store, telescope_store: Store) -> None:
    rows = store.query("SELECT actor, action, entity_id FROM audit_log ORDER BY id")
    assert [(r["action"], r["entity_id"]) for r in rows] == [
        ("site.create", "cerro-alto"),
        ("telescope.create", "tel-1"),
    ]
    assert all(r["actor"] == ACTOR for r in rows)


def test_telescope_hourly_rate_parsing(store: Store) -> None:
    seed_site(store)
    telescope = create_telescope(
        store,
        actor=ACTOR,
        code="tel-9",
        site_code="cerro-alto",
        name="Priced",
        aperture_m=1.0,
        focal_ratio=8.0,
        mount_type="fork",
        hourly_rate="85.50",
    )
    assert telescope["hourly_rate_cents"] == 8550
    for bad, code in (("10.001", "fractional_cents"), ("-5", "out_of_range")):
        with raises_code(ValidationError, code):
            create_telescope(
                store,
                actor=ACTOR,
                code="tel-x",
                site_code="cerro-alto",
                name="Bad",
                aperture_m=1.0,
                focal_ratio=8.0,
                mount_type="fork",
                hourly_rate=bad,
            )


def test_site_maintenance_and_telescope_on_decommissioned_site(store: Store) -> None:
    seed_site(store)
    site = set_site_status(store, actor=ACTOR, code="cerro-alto", status="maintenance")
    assert site["status"] == "maintenance"
    set_site_status(store, actor=ACTOR, code="cerro-alto", status="decommissioned")
    with raises_code(ConflictError, "site_decommissioned"):
        create_telescope(
            store,
            actor=ACTOR,
            code="tel-late",
            site_code="cerro-alto",
            name="Too Late",
            aperture_m=1.0,
            focal_ratio=8.0,
            mount_type="fork",
        )


def test_mount_refuses_decommissioned_telescope_and_mounted_maintenance(assets: Store) -> None:
    # The assets fixture seeds cam-1 already mounted on tel-1.
    with raises_code(ConflictError, "instrument_mounted"):
        set_instrument_maintenance(assets, actor=ACTOR, code="cam-1", in_maintenance=True)
    unmount_instrument(assets, actor=ACTOR, code="cam-1")
    set_telescope_status(assets, actor=ACTOR, code="tel-1", status="decommissioned")
    with raises_code(ConflictError, "telescope_decommissioned"):
        mount_instrument(assets, actor=ACTOR, code="cam-1", telescope_code="tel-1")


def test_coded_values_initial_status() -> None:
    from astrovault.registry_common import coded_values

    active = coded_values("site-1", name="Cerro Alto")
    assert active == {"code": "site-1", "status": "active", "name": "Cerro Alto"}
    draft = coded_values("grant-1", status="draft", title="Survey")
    assert draft["status"] == "draft" and draft["code"] == "grant-1"
    assert draft["title"] == "Survey"
    pending = coded_values("ms-1", status="pending", grant_code="grant-1")
    assert pending["status"] == "pending"
    assert pending["grant_code"] == "grant-1"
