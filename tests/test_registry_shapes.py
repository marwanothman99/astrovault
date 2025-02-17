"""Registry shape factories: unknown list filters are refused."""

from astrovault.errors import ValidationError
from astrovault.sites import list_sites
from astrovault.store import Store
from astrovault.telescopes import list_telescopes
from tests.conftest import raises_code


def test_lister_unknown_filters_refused(store: Store) -> None:
    with raises_code(ValidationError, "unknown_filter", 2):
        list_sites(store, bogus="x")  # type: ignore[call-arg]
    with raises_code(ValidationError, "unknown_filter", 2):
        list_telescopes(store, bogus="x")  # type: ignore[call-arg]
    # The declared equality filter still works, as does no filter.
    assert list_telescopes(store, site_code="cerro-alto") == ([], 0)
    assert list_sites(store) == ([], 0)


def test_equals_clauses_bind_optional_filters(store: Store) -> None:
    """Optional equality filters: None matches all, values bind, names check."""
    from astrovault import registry_common as rc
    from tests.conftest import make_site, make_telescope

    fragment, params = rc.equals_clauses({"s.status": "active", "s.code": None})
    assert fragment == (
        "(:status IS NULL OR s.status = :status) " "AND (:code IS NULL OR s.code = :code)"
    )
    assert params == {"status": "active", "code": None}
    for bogus in ("status; DROP TABLE sites", "s.status--", "Status", "s..status"):
        with raises_code(ValidationError, "unknown_column", 2):
            rc.equals_clauses({bogus: "active"})

    make_site(store)
    make_site(store, "puna", name="Puna Station")
    make_telescope(store)
    rows, total = rc.paged_table(
        store, "sites", equals={"code": "puna"}, order_by="code", page=(10, 0)
    )
    assert total == 1 and rows[0]["name"] == "Puna Station"
    rows, total = rc.paged_table(
        store, "sites", equals={"code": None}, order_by="code", page=(10, 0)
    )
    assert total == 2 and [row["code"] for row in rows] == ["cerro-alto", "puna"]
    rows, total = rc.paged_rows(
        store,
        select="t.code AS telescope_code, s.code AS site_code",
        from_sql="FROM telescopes t JOIN sites s ON s.code = t.site_code",
        equals={"s.code": "cerro-alto", "t.status": None},
        where="t.aperture_m > :min_aperture",
        params={"min_aperture": 1.0},
        order_by="t.code",
        page=(10, 0),
    )
    assert total == 1
    assert rows[0]["telescope_code"] == "tel-1" and rows[0]["site_code"] == "cerro-alto"
    rows, total = rc.paged_rows(
        store,
        select="t.code AS telescope_code",
        from_sql="FROM telescopes t",
        equals={"t.site_code": "puna"},
        order_by="t.code",
        page=(10, 0),
    )
    assert (rows, total) == ([], 0)
    with raises_code(ValidationError, "unknown_column", 2):
        rc.paged_table(store, "sites", equals={"code OR 1=1": "x"}, order_by="code", page=(10, 0))


def test_entity_shapes_share_identity_and_enrichment(store: Store) -> None:
    from astrovault.registry_shapes import entity_shapes, inserter, read_shapes
    from tests.conftest import ACTOR, make_site

    make_site(store)
    make_site(store, "puna", name="Puna Station")

    def enrich(row: dict) -> dict:
        row["display_name"] = str(row["name"]).upper()
        return row

    get_site, list_sites_enriched, set_status = entity_shapes(
        "sites",
        "site",
        ("active", "maintenance", "decommissioned"),
        {
            "active": ("maintenance", "decommissioned"),
            "maintenance": ("active", "decommissioned"),
            "decommissioned": (),
        },
        ("code", "name"),
        enrich=enrich,
    )
    assert get_site(store, "puna")["display_name"] == "PUNA STATION"
    rows, total = list_sites_enriched(store)
    assert total == 2 and rows[0]["display_name"] == "CERRO ALTO"
    changed = set_status(store, actor=ACTOR, code="puna", status="maintenance")
    assert changed["status"] == "maintenance"
    assert changed["display_name"] == "PUNA STATION"
    get_only, list_only = read_shapes(
        "sites", "site", ("active", "maintenance", "decommissioned"), ("code", "name")
    )
    assert get_only(store, "cerro-alto")["name"] == "Cerro Alto"
    assert list_only(store)[1] == 2
    insert_site = inserter("sites", "site", enrich=enrich)
    with store.transaction():
        inserted = insert_site(
            store,
            {
                "code": "atacama",
                "name": "Atacama",
                "status": "active",
                "country": "Chile",
                "latitude_deg": -23.0,
                "longitude_deg": -67.0,
                "elevation_m": 5000.0,
                "timezone": "UTC",
                "notes": "",
            },
            ACTOR,
            name="Atacama",
        )
    assert inserted["display_name"] == "ATACAMA"
    assert get_site(store, "atacama")["elevation_m"] == 5000.0


def test_query_lister_unknown_filter_refused(store: Store) -> None:
    from astrovault.allocations import list_allocations

    with raises_code(ValidationError, "unknown_filter", 2):
        list_allocations(store, bogus="x")  # type: ignore[call-arg]
    assert list_allocations(store) == ([], 0)


def test_insert_audited_duplicate_email_names_holder(store: Store) -> None:
    from astrovault.errors import ConflictError
    from astrovault.registry_shapes import insert_audited
    from tests.conftest import ACTOR, make_staff

    make_staff(store)
    values = {
        "code": "op-2",
        "full_name": "Second Operator",
        "email": "op-1@example.org",
        "staff_role": "operator",
        "home_site_code": None,
        "max_shift_minutes": 720,
        "min_rest_minutes": 480,
        "status": "active",
    }
    with raises_code(ConflictError, "email_taken", 1) as caught:
        insert_audited(
            store, "staff_members", "staff_member", values, actor=ACTOR, unique_email=True
        )
    assert "op-1" in caught.value.message


def test_optional_scope_filters() -> None:
    from astrovault.safety_common import optional_scope_filters

    assert optional_scope_filters(None, None) == (None, None)
    assert optional_scope_filters("site", "cerro-alto") == ("site", "cerro-alto")
    with raises_code(ValidationError, "invalid_choice", 2):
        optional_scope_filters("planet", None)
