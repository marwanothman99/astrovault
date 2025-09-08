"""VO access rules, cone search, export, saved queries, migration 21.

Embargo scenario (judged as of 2027-06-01 unless stated): pub-1
validated, embargo ended 2027-01-01 (public); emb-1 validated,
embargo until 2028-06-01 (hidden); fresh-1 produced only (hidden);
gone-1 validated then withdrawn (hidden). The captured exposure
behind pub-1 is visible; a captured exposure behind only an
embargoed product and a planned exposure are not. Subjects follow
their product; publications show only once published.
"""

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from astrovault.archive import withdraw_product
from astrovault.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from astrovault.exposures import capture_exposure
from astrovault.health import health
from astrovault.metrics import metrics
from astrovault.metrics_prometheus import render_prometheus
from astrovault.products import validate_product
from astrovault.run_lifecycle import start_run
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from astrovault.targets import set_target_status
from astrovault.vo_catalogue import get_table, list_columns, list_tables
from astrovault.vo_cone import cone_search
from astrovault.vo_export import render_result
from astrovault.vo_query import execute_query
from astrovault.vo_saved import (
    create_saved_query,
    delete_saved_query,
    get_saved_query,
    list_saved_queries,
    run_saved_query,
    update_saved_query,
)
from tests.conftest import (
    ACTOR,
    make_exposure,
    make_target,
    raises_code,
    store_at_latest,
    store_at_schema,
    table_names,
)
from tests.test_classification import active_project, make_subject
from tests.test_products import product
from tests.test_publications import advance, make_publication

AS_OF = "2027-06-01"


def seed_public_data(store: Store) -> int:
    """The embargo scenario; returns the public exposure's id."""
    start_run(store, actor=ACTOR, code="run-1")
    public_exposure = make_exposure(store)
    capture_exposure(store, actor=ACTOR, exposure_id=int(public_exposure["id"]))
    product(
        store,
        "pub-1",
        exposure_id=int(public_exposure["id"]),
        run_code=None,
        proprietary_until="2027-01-01",
    )
    validate_product(store, actor=ACTOR, code="pub-1")
    hidden_exposure = make_exposure(store, started_at="2027-03-01T21:00:00Z")
    capture_exposure(store, actor=ACTOR, exposure_id=int(hidden_exposure["id"]))
    product(
        store,
        "emb-1",
        exposure_id=int(hidden_exposure["id"]),
        run_code=None,
        proprietary_until="2028-06-01",
    )
    validate_product(store, actor=ACTOR, code="emb-1")
    make_exposure(store, started_at="2027-03-01T22:00:00Z")  # stays planned
    product(store, "fresh-1", proprietary_until="2020-01-01")
    product(store, "gone-1", proprietary_until="2020-01-01")
    validate_product(store, actor=ACTOR, code="gone-1")
    withdraw_product(store, actor=ACTOR, code="gone-1", reason="bad calibration")
    make_publication(store, "paper-1")
    advance(
        store,
        "paper-1",
        ("submitted", "2027-02-01"),
        ("in-review", "2027-02-15"),
        ("accepted", "2027-05-01"),
        ("published", "2027-08-01"),
    )
    make_publication(store, "draft-1", kind="preprint")
    active_project(store)
    make_subject(store, "subj-pub", product_code="pub-1")
    make_subject(store, "subj-emb", product_code="emb-1")
    make_subject(store, "subj-none")
    return int(public_exposure["id"])


def query_codes(store: Store, adql: str, as_of: str = AS_OF) -> list[str]:
    result = execute_query(store, adql, as_of=as_of)
    return [str(row["code"]) for row in result["records"]]  # type: ignore[attr-defined]


def test_embargo_and_publication_access_rules(store: Store, run_with_target: Store) -> None:
    public_exposure = seed_public_data(store)
    assert query_codes(store, "SELECT code FROM products") == ["pub-1"]
    assert query_codes(store, "SELECT code FROM publications") == ["paper-1"]
    assert query_codes(store, "SELECT code FROM subjects") == ["subj-pub"]
    exposures = execute_query(store, "SELECT id FROM exposures", as_of=AS_OF)
    assert [row["id"] for row in exposures["records"]] == [public_exposure]  # type: ignore[attr-defined]
    # The embargo covers proprietary_until inclusively.
    assert query_codes(store, "SELECT code FROM products", as_of="2027-01-01") == []
    assert query_codes(store, "SELECT code FROM products", as_of="2027-01-02") == ["pub-1"]
    # Even a query naming the embargoed row cannot reach it.
    assert query_codes(store, "SELECT code FROM products WHERE code = 'emb-1'") == []
    assert query_codes(store, "SELECT code FROM publications WHERE status = 'draft'") == []


def test_catalogue_listing_and_column_specs(store: Store, run_with_target: Store) -> None:
    seed_public_data(store)
    rows, total = list_tables(store, as_of=AS_OF)
    assert total == 7
    by_name = {row["name"]: row for row in rows}
    assert by_name["products"]["visible_rows"] == 1
    assert by_name["publications"]["visible_rows"] == 1
    assert by_name["targets"]["visible_rows"] == 2  # m31, m42 from the run seed
    assert "embargo" in str(by_name["products"]["access_rule"])
    columns, count = list_columns(store, "TARGETS")
    assert count == 8
    ra = next(row for row in columns if row["name"] == "ra_deg")
    assert ra["datatype"] == "double" and ra["unit"] == "deg" and ra["ucd"] == "pos.eq.ra"
    with raises_code(ValidationError, "unknown_vo_table"):
        list_columns(store, "actors")
    with raises_code(ValidationError, "unknown_vo_table"):
        get_table("audit_log")
    with raises_code(ValidationError, "invalid_date"):
        list_tables(store, as_of="2027-13-01")
    default_rows, _ = list_tables(store)
    assert default_rows[0]["as_of"]  # today, resolved


def test_internal_columns_are_not_in_the_catalogue(store: Store) -> None:
    for adql in [
        "SELECT file_path FROM products",
        "SELECT checksum_sha256 FROM products",
        "SELECT gold_answer FROM subjects",
        "SELECT notes FROM targets",
        "SELECT hourly_rate_cents FROM telescopes",
    ]:
        with raises_code(ValidationError, "unknown_vo_column"):
            execute_query(store, adql)


# --- cone search ------------------------------------------------------------


def seed_cone_targets(store: Store) -> None:
    positions = [
        ("east-1", 0.5, 0.0),
        ("west-1", 359.5, 0.0),
        ("edge-1", 0.0, 1.0),
        ("far-1", 180.0, -40.0),
        ("pole-a", 10.0, 89.0),
        ("pole-b", 200.0, 89.5),
        ("south-a", 90.0, -89.0),
        ("south-b", 270.0, -89.5),
    ]
    for code, ra, dec in positions:
        make_target(
            store,
            code,
            name=code,
            object_type="star",
            ra_deg=ra,
            dec_deg=dec,
            ra_sexagesimal=None,
            dec_sexagesimal=None,
            magnitude=None,
        )


def cone_codes(store: Store, **kwargs: object) -> list[str]:
    result = cone_search(store, **kwargs)  # type: ignore[arg-type]
    return [str(row["code"]) for row in result["records"]]  # type: ignore[attr-defined]


def test_cone_wrap_poles_boundary_and_paging(store: Store) -> None:
    seed_cone_targets(store)
    wrapped = cone_search(store, ra_deg=0.0, dec_deg=0.0, radius_deg=1.0)
    assert [row["code"] for row in wrapped["records"]] == ["east-1", "west-1", "edge-1"]  # type: ignore[attr-defined]
    assert wrapped["total"] == 3
    assert wrapped["records"][0]["separation_deg"] == 0.5  # type: ignore[index]
    # Wrap the other way: centre just west of 0h reaches east-1.
    assert "east-1" in cone_codes(store, ra_deg=359.8, dec_deg=0.0, radius_deg=1.0)
    assert "west-1" in cone_codes(store, ra_deg=0.2, dec_deg=0.0, radius_deg=1.0)
    north = cone_codes(store, ra_deg=0.0, dec_deg=89.0, radius_deg=2.0)
    assert north == ["pole-a", "pole-b"]  # every RA is near the pole
    south = cone_codes(store, ra_deg=0.0, dec_deg=-89.0, radius_deg=2.0)
    assert south == ["south-b", "south-a"]
    page = cone_search(store, ra_deg=0.0, dec_deg=0.0, radius_deg=1.0, limit=2, offset=2)
    assert [row["code"] for row in page["records"]] == ["edge-1"] and page["total"] == 3  # type: ignore[attr-defined]
    set_target_status(store, actor=ACTOR, code="east-1", status="retired")
    assert cone_codes(store, ra_deg=0.0, dec_deg=0.0, radius_deg=1.0) == ["west-1", "edge-1"]


def test_cone_validation(store: Store) -> None:
    cases = [
        ({"ra_deg": 360.0, "dec_deg": 0.0, "radius_deg": 1.0}, "out_of_range"),
        ({"ra_deg": -1.0, "dec_deg": 0.0, "radius_deg": 1.0}, "out_of_range"),
        ({"ra_deg": 0.0, "dec_deg": 91.0, "radius_deg": 1.0}, "out_of_range"),
        ({"ra_deg": 0.0, "dec_deg": 0.0, "radius_deg": 0.0}, "out_of_range"),
        ({"ra_deg": 0.0, "dec_deg": 0.0, "radius_deg": 181.0}, "out_of_range"),
        ({"ra_deg": 0.0, "dec_deg": 0.0, "radius_deg": 1.0, "limit": 0}, "out_of_range"),
        ({"ra_deg": 0.0, "dec_deg": 0.0, "radius_deg": 1.0, "offset": -1}, "out_of_range"),
    ]
    for kwargs, code in cases:
        with raises_code(ValidationError, code):
            cone_search(store, **kwargs)  # type: ignore[arg-type]


# --- export -----------------------------------------------------------------


def sample_result() -> dict[str, object]:
    return {
        "table": "targets",
        "as_of": AS_OF,
        "truncated": True,
        "columns": [
            {
                "name": "code",
                "datatype": "char",
                "unit": None,
                "ucd": "meta.id",
                "description": "stable <code> & name",
            },
            {
                "name": "magnitude",
                "datatype": "double",
                "unit": "mag",
                "ucd": "phot.mag",
                "description": "brightness",
            },
            {
                "name": "size_bytes",
                "datatype": "int",
                "unit": "byte",
                "ucd": None,
                "description": "size",
            },
        ],
        "records": [
            {"code": "a<&>\"'b", "magnitude": 3.4, "size_bytes": 42},
            {"code": "ctrl\x01x", "magnitude": None, "size_bytes": None},
        ],
        "row_count": 2,
    }


def test_votable_export_escaping_and_structure() -> None:
    text = render_result(sample_result(), "votable")
    assert text == render_result(sample_result(), "votable")  # deterministic
    assert 'name="truncated" value="true"' in text
    assert "a&lt;&amp;&gt;" in text and "\x01" not in text and "\ufffd" in text
    root = ET.fromstring(text)  # noqa: S314 - parsing our own generated export
    ns = {"v": "http://www.ivoa.net/xml/VOTable/v1.3"}
    fields = root.findall(".//v:FIELD", ns)
    assert [f.get("name") for f in fields] == ["code", "magnitude", "size_bytes"]
    assert fields[0].get("arraysize") == "*" and fields[1].get("unit") == "mag"
    rows = root.findall(".//v:TR", ns)
    assert len(rows) == 2
    assert rows[0].findall("v:TD", ns)[0].text == "a<&>\"'b"
    assert rows[1].findall("v:TD", ns)[1].text is None  # null is an empty cell


def test_csv_and_json_export() -> None:
    result = sample_result()
    csv_text = render_result(result, "csv")
    assert csv_text.splitlines()[0] == "code,magnitude,size_bytes"
    assert '"a<&>""\'b",3.4,42' in csv_text
    assert render_result(result, "json").endswith("}\n")
    cone_like = {**sample_result(), "total": 5}
    del cone_like["truncated"]
    assert 'name="total" value="5"' in render_result(cone_like, "votable")
    with raises_code(ValidationError, "invalid_choice"):
        render_result(result, "fits")


# --- saved queries ------------------------------------------------------------


def save(store: Store, code: str = "bright", **overrides: object) -> dict:  # type: ignore[type-arg]
    values: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "name": "Bright targets",
        "adql": "SELECT code FROM targets WHERE magnitude < 5",
    }
    values.update(overrides)
    return create_saved_query(store, **values)  # type: ignore[arg-type]


def test_saved_query_lifecycle_and_sharing(store: Store) -> None:
    make_target(store)
    created = save(store)
    assert created["visibility"] == "private" and created["run_count"] == 0
    save(store, "shared", visibility="public", actor="other-ops")
    with raises_code(ConflictError, "saved_query_exists"):
        save(store)
    with raises_code(ValidationError, "unknown_vo_column"):
        save(store, "bad-1", adql="SELECT nope FROM targets")
    with raises_code(ValidationError, "invalid_choice"):
        save(store, "bad-2", visibility="friends")
    # Visibility: owner sees both, strangers and anonymous see public only.
    assert get_saved_query(store, "bright", actor=ACTOR)["code"] == "bright"
    with raises_code(PermissionDeniedError, "saved_query_private", exit_code=1):
        get_saved_query(store, "bright", actor="other-ops")
    with raises_code(PermissionDeniedError, "saved_query_private"):
        get_saved_query(store, "bright")
    mine, mine_total = list_saved_queries(store, actor=ACTOR)
    assert mine_total == 2 and [row["code"] for row in mine] == ["bright", "shared"]
    anon, anon_total = list_saved_queries(store)
    assert anon_total == 1 and anon[0]["code"] == "shared"
    public, _ = list_saved_queries(store, actor=ACTOR, visibility="public")
    assert [row["code"] for row in public] == ["shared"]
    owned, _ = list_saved_queries(store, actor=ACTOR, owner_actor="other-ops")
    assert [row["code"] for row in owned] == ["shared"]
    with raises_code(NotFoundError, "saved_query_not_found"):
        get_saved_query(store, "ghost", actor=ACTOR)


def test_saved_query_update_delete_and_run(store: Store) -> None:
    make_target(store)
    save(store)
    with raises_code(PermissionDeniedError, "saved_query_not_owner"):
        update_saved_query(store, actor="other-ops", code="bright", name="Hijack")
    with raises_code(ValidationError, "no_changes"):
        update_saved_query(store, actor=ACTOR, code="bright")
    with raises_code(ValidationError, "adql_unsupported"):
        update_saved_query(
            store, actor=ACTOR, code="bright", adql="SELECT code FROM targets JOIN x"
        )
    updated = update_saved_query(
        store,
        actor=ACTOR,
        code="bright",
        name="Brightest",
        visibility="public",
        adql="SELECT code, magnitude FROM targets ORDER BY magnitude",
        notes="curated",
    )
    assert updated["name"] == "Brightest" and updated["visibility"] == "public"
    result = run_saved_query(store, actor="other-ops", code="bright")
    assert result["row_count"] == 1 and result["run_count"] == 1
    assert result["last_run_at"]
    again = run_saved_query(store, actor=ACTOR, code="bright", max_rows=1)
    assert again["run_count"] == 2 and again["truncated"] is False
    save(store, "secret")
    with raises_code(PermissionDeniedError, "saved_query_private"):
        run_saved_query(store, actor="other-ops", code="secret")
    assert get_saved_query(store, "secret", actor=ACTOR)["run_count"] == 0
    with raises_code(PermissionDeniedError, "saved_query_not_owner"):
        delete_saved_query(store, actor="other-ops", code="bright")
    deleted = delete_saved_query(store, actor=ACTOR, code="bright")
    assert deleted["deleted"] is True
    with raises_code(NotFoundError, "saved_query_not_found"):
        get_saved_query(store, "bright", actor=ACTOR)
    actions = [
        row["action"]
        for row in store.query(
            "SELECT action FROM audit_log WHERE entity = 'saved_query' ORDER BY id"
        )
    ]
    assert actions == [
        "saved_query.create",
        "saved_query.update",
        "saved_query.run",
        "saved_query.run",
        "saved_query.create",
        "saved_query.delete",
    ]


def test_metrics_health_and_prometheus_carry_vo_counts(store: Store) -> None:
    make_target(store)
    save(store)
    save(store, "shared", visibility="public")
    run_saved_query(store, actor=ACTOR, code="bright")
    payload = metrics(store)
    assert payload["vo"] == {
        "saved_queries": 2,
        "public_saved_queries": 1,
        "saved_query_runs": 1,
    }
    report = health(store)
    assert report["counts"]["saved_queries"] == 2  # type: ignore[index]
    assert report["vo"] == payload["vo"]
    assert "saved_queries" in render_prometheus(store)


def test_migration_21_upgrade_preserves_data(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "upgrade.db"
    with store_at_schema(path, monkeypatch, 20) as old:
        assert old.schema_version() == 20
        assert "saved_queries" not in table_names(old)
        make_target(old)
    with store_at_latest(path, monkeypatch) as upgraded:
        assert upgraded.schema_version() == LATEST_VERSION == 21
        assert "saved_queries" in table_names(upgraded)
        assert query_codes(upgraded, "SELECT code FROM targets", as_of=AS_OF) == ["m31"]
        save(upgraded)
        assert get_saved_query(upgraded, "bright", actor=ACTOR)["run_count"] == 0


@pytest.mark.parametrize("adql", ["SELECT code FROM sites", "SELECT code FROM telescopes"])
def test_facility_tables_queryable(store: Store, adql: str) -> None:
    result = execute_query(store, adql)
    assert result["row_count"] == 0
