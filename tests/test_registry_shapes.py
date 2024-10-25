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
        store, "sites", equals={"code": "puna"}, order_by="code", limit=10, offset=0
    )
    assert total == 1 and rows[0]["name"] == "Puna Station"
    rows, total = rc.paged_table(
        store, "sites", equals={"code": None}, order_by="code", limit=10, offset=0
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
        limit=10,
        offset=0,
    )
    assert total == 1
    assert rows[0]["telescope_code"] == "tel-1" and rows[0]["site_code"] == "cerro-alto"
    rows, total = rc.paged_rows(
        store,
        select="t.code AS telescope_code",
        from_sql="FROM telescopes t",
        equals={"t.site_code": "puna"},
        order_by="t.code",
        limit=10,
        offset=0,
    )
    assert (rows, total) == ([], 0)
    with raises_code(ValidationError, "unknown_column", 2):
        rc.paged_table(
            store, "sites", equals={"code OR 1=1": "x"}, order_by="code", limit=10, offset=0
        )
