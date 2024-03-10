"""Import/export: bundle round-trip, CSV guard, row failure semantics."""

from __future__ import annotations  # noqa: I001 - grouped domain imports below

import json
from pathlib import Path

import pytest

from astrovault import actors, archive, calibration_plans
from astrovault import cycles, instruments, people, proposals
from astrovault import sites, targets, telescopes, visitor_programs
from astrovault.errors import ValidationError
from astrovault.portability_export import build_bundle, export_data, guard_cell, unguard_cell
from astrovault.portability_import import import_data, import_sections, parse_bundle, parse_csv
from astrovault.portability_specs import ENTITIES, ENTITY_MAP
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code


def seed_rich(store: Store) -> None:
    def call(func: object, **kwargs: object) -> object:
        return func(store, actor=ACTOR, **kwargs)  # type: ignore[operator]

    call(actors.create_actor, code="root", name="Root", role="admin")
    call(actors.create_actor, code="old-op", name="Old Op")
    call(actors.set_actor_status, code="old-op", status="disabled")
    call(
        sites.create_site,
        code="cerro",
        name="=Cerro Alto",
        latitude_deg=-30.2,
        longitude_deg=-70.7,
        elevation_m=2200,
        country="Chile",
        notes="@summit",
    )
    call(
        telescopes.create_telescope,
        code="tel-1",
        site_code="cerro",
        name="Reflector",
        aperture_m=2.2,
        focal_ratio=8,
        mount_type="equatorial",
        hourly_rate_cents=12000,
    )
    call(
        instruments.create_instrument,
        code="cam-1",
        name="Camera",
        kind="imager",
        detector="CCD",
        pixel_scale_arcsec=0.25,
    )
    call(instruments.mount_instrument, code="cam-1", telescope_code="tel-1")
    call(
        people.create_institution, code="inst", name="Institute", contact_email="office@example.org"
    )
    call(
        people.create_investigator,
        code="pi-1",
        institution_code="inst",
        full_name="Pat",
        email="pat@example.org",
        role="principal-investigator",
    )
    call(
        cycles.create_cycle,
        code="cyc",
        name="2027A",
        starts_on="2027-02-01",
        ends_on="2027-07-31",
        min_reviews=1,
        max_requested_minutes=6001,
    )
    call(
        proposals.create_proposal,
        code="prop-1",
        cycle_code="cyc",
        pi_code="pi-1",
        title="Transits",
        abstract="We observe",
        science_category="exoplanets",
        requested_minutes=61,
    )
    call(cycles.set_cycle_status, code="cyc", status="open")
    call(proposals.submit_proposal, code="prop-1")
    call(
        targets.create_target,
        code="m31",
        name="Andromeda",
        object_type="galaxy",
        ra_deg=10.68,
        dec_deg=41.27,
        magnitude=3.4,
        catalogue="Messier",
    )
    call(targets.set_target_status, code="m31", status="retired")
    call(
        archive.create_archive_location,
        code="tape-1",
        name="Tape",
        medium="tape",
        capacity_bytes=10**12,
    )
    call(archive.set_archive_location_status, code="tape-1", status="full")
    call(
        calibration_plans.create_calibration_plan,
        code="flat",
        instrument_code="cam-1",
        kind="flat",
        cadence="nightly",
        required_count=10,
        exposure_ms=2501,
    )
    call(calibration_plans.set_calibration_plan_status, code="flat", status="retired")
    call(
        visitor_programs.create_program,
        code="pub",
        name="Public Night",
        site_code="cerro",
        kind="public-night",
        capacity=40,
        starts_at="2027-04-10T20:00:00Z",
        ends_at="2027-04-10T23:00:00Z",
        ticket_price_cents=1250,
        guide_code="pi-1",
    )
    call(visitor_programs.set_program_status, code="pub", status="open")
    call(telescopes.set_telescope_status, code="tel-1", status="maintenance")
    call(sites.set_site_status, code="cerro", status="maintenance")
    call(people.set_institution_status, code="inst", status="suspended")


def test_bundle_round_trip_rich(store: Store, tmp_path: Path) -> None:
    seed_rich(store)
    bundle = build_bundle(store, ENTITIES)
    assert bundle["format"] == "astrovault-bundle" and bundle["format_version"] == 1
    assert bundle["counts"]["sites"] == 1  # type: ignore[index]
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps(bundle))
    with Store(tmp_path / "fresh.db") as fresh:
        report, _kind, code = import_data(fresh, actor=ACTOR, path=str(path))
        assert code == 0 and report["failures"] == [] and report["warnings"] == []
        again = build_bundle(fresh, ENTITIES)
    bundle.pop("exported_at")
    again.pop("exported_at")
    assert again == bundle


def test_export_filters_and_file_summary(store: Store, tmp_path: Path) -> None:
    seed_rich(store)
    payload, kind = export_data(store, actor=ACTOR, entities="sites,telescopes")
    assert kind == "text"
    bundle = json.loads(str(payload))
    assert list(bundle["entities"]) == ["sites", "telescopes"]
    out = tmp_path / "sub" / "sites.csv"
    payload, kind = export_data(
        store, actor=ACTOR, output_format="csv", entity="sites", output=str(out)
    )
    assert kind == "data" and payload["counts"] == {"sites": 1}  # type: ignore[index]
    text = out.read_text()
    assert "'=Cerro Alto" in text and "'@summit" in text  # formula guard
    with raises_code(ValidationError, "unknown_entity", 2):
        export_data(store, actor=ACTOR, entities="sites,widgets")
    with raises_code(ValidationError, "entity_required", 2):
        export_data(store, actor=ACTOR, output_format="csv")
    with raises_code(ValidationError, "csv_single_entity", 2):
        export_data(store, actor=ACTOR, output_format="csv", entities="sites", entity="sites")
    with raises_code(ValidationError, "json_entities_filter", 2):
        export_data(store, actor=ACTOR, entity="sites")
    with raises_code(ValidationError, "invalid_format", 2):
        export_data(store, actor=ACTOR, output_format="yaml")


@pytest.mark.parametrize("raw", ["=1+1", "+cmd", "-2", "@sum", "  =x", "'=x", "plain", "'quoted"])
def test_formula_guard_round_trip(raw: str) -> None:
    assert unguard_cell(guard_cell(raw)) == raw


def test_csv_round_trip_and_header_guard(store: Store, tmp_path: Path) -> None:
    seed_rich(store)
    payload, _kind = export_data(store, actor=ACTOR, output_format="csv", entity="sites")
    path = tmp_path / "sites.csv"
    path.write_text(str(payload))
    with Store(tmp_path / "fresh.db") as fresh:
        report, _k, code = import_data(
            fresh, actor=ACTOR, path=str(path), input_format="csv", entity="sites"
        )
        assert code == 0 and report["applied"] == 1
        assert sites.get_site(fresh, "cerro")["name"] == "=Cerro Alto"
    with raises_code(ValidationError, "csv_header_mismatch", 2):
        parse_csv(ENTITY_MAP["sites"], "code,name\nx,y\n")
    with raises_code(ValidationError, "csv_empty", 2):
        parse_csv(ENTITY_MAP["sites"], "")


def imp(store: Store, sections: dict[str, list[object]], **kwargs: object) -> dict[str, object]:
    """Import sections as the test actor from a nominal source."""
    return import_sections(store, actor=ACTOR, sections=sections, source="test", **kwargs)  # type: ignore[arg-type]


def site_row(code: str, **overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "code": code,
        "name": code.title(),
        "latitude_deg": 1.0,
        "longitude_deg": 2.0,
        "elevation_m": 100.0,
        "timezone": "UTC",
        "status": "active",
    }
    row.update(overrides)
    return row


def test_all_or_nothing_then_skip_invalid(store: Store) -> None:
    sections = {
        "sites": [site_row("good"), site_row("bad", latitude_deg=999.0), site_row("also-good")]
    }
    report = imp(store, sections)
    assert report["applied"] == 0 and report["would_apply"] == 2
    assert report["failures"][0]["row"] == 2  # type: ignore[index]
    assert report["failures"][0]["code"] == "bad"  # type: ignore[index]
    assert not store.exists("sites", "good")  # whole file rolled back
    report = imp(store, sections, skip_invalid=True)
    assert report["applied"] == 2 and len(report["failures"]) == 1  # type: ignore[arg-type]
    assert store.exists("sites", "good") and not store.exists("sites", "bad")
    actions = [r["action"] for r in store.query("SELECT action FROM audit_log ORDER BY id")]
    assert actions.count("site.create") == 2 and actions[-1] == "import.summary"


def test_dry_run_writes_nothing(store: Store) -> None:
    report = imp(store, {"sites": [site_row("dry")]}, dry_run=True)
    assert report["applied"] == 0 and report["would_apply"] == 1
    assert not store.exists("sites", "dry")
    assert store.query("SELECT * FROM audit_log") == []


def test_duplicate_refused_then_update_existing(store: Store) -> None:
    imp(store, {"sites": [site_row("dup")]})
    report = imp(store, {"sites": [site_row("dup")]})
    assert report["failures"][0]["error"] == "duplicate_code"  # type: ignore[index]
    changed = site_row("dup", name="Renamed", status="maintenance")
    report = imp(store, {"sites": [changed]}, update_existing=True)
    assert report["counts"]["sites"]["updated"] == 1  # type: ignore[index]
    row = sites.get_site(store, "dup")
    assert row["name"] == "Renamed" and row["status"] == "maintenance"
    audit = store.query("SELECT action FROM audit_log WHERE action = 'import.update'")
    assert len(audit) == 1
    # Update still validates: bad latitude and unreachable status fail the row.
    bad = site_row("dup", latitude_deg=-999.0)
    report = imp(store, {"sites": [bad]}, update_existing=True)
    assert report["failures"] and sites.get_site(store, "dup")["latitude_deg"] == 1.0


def test_unknown_fields_types_and_missing_are_row_failures(store: Store) -> None:
    rows: list[object] = [
        site_row("a1", surprise=1),
        site_row("a2", latitude_deg="north"),
        {"code": "a3"},
        "not-an-object",
        site_row("a4", status="exploded"),
        site_row("a5", elevation_m=True),
    ]
    report = imp(store, {"sites": rows}, skip_invalid=True)
    errors = [failure["error"] for failure in report["failures"]]  # type: ignore[union-attr]
    assert errors == [
        "unknown_field",
        "invalid_field_type",
        "missing_field",
        "row_not_object",
        "invalid_choice",
        "invalid_field_type",
    ]
    assert report["applied"] == 0


def test_envelope_refusals_are_exit_2() -> None:
    cases = [
        ("{not json", "malformed_json"),
        ("[1,2]", "bundle_not_object"),
        ('{"format": "other", "format_version": 1, "entities": {}}', "unknown_bundle_format"),
        (
            '{"format": "astrovault-bundle", "format_version": 99, "entities": {}}',
            "format_version_mismatch",
        ),
        (
            '{"format": "astrovault-bundle", "format_version": 1, "schema_version": 999,'
            ' "entities": {}}',
            "schema_version_too_new",
        ),
        ('{"format": "astrovault-bundle", "format_version": 1}', "bundle_entities_missing"),
        (
            '{"format": "astrovault-bundle", "format_version": 1, "entities": {"widgets": []}}',
            "unknown_entity",
        ),
        (
            '{"format": "astrovault-bundle", "format_version": 1, "entities": {"sites": {}}}',
            "bundle_rows_not_list",
        ),
    ]
    for text, code in cases:
        with raises_code(ValidationError, code, 2):
            parse_bundle(text)


def test_decision_and_full_states_downgrade_with_warning(store: Store, tmp_path: Path) -> None:
    seed_rich(store)
    bundle = build_bundle(store, ENTITIES)
    bundle["entities"]["proposals"][0]["status"] = "accepted"  # type: ignore[index]
    bundle["entities"]["visitor_programs"][0]["status"] = "full"  # type: ignore[index]
    path = tmp_path / "b.json"
    path.write_text(json.dumps(bundle))
    with Store(tmp_path / "fresh.db") as fresh:
        report, _kind, code = import_data(fresh, actor=ACTOR, path=str(path))
        assert code == 1 and len(report["warnings"]) == 2  # type: ignore[arg-type]
        assert proposals.get_proposal(fresh, "prop-1")["status"] == "submitted"
        assert visitor_programs.get_program(fresh, "pub")["status"] == "open"


def test_bundle_section_order_does_not_matter(store: Store) -> None:
    """References resolve in dependency order, not bundle order."""
    sections: dict[str, list[object]] = {
        "telescopes": [
            {
                "code": "tel-9",
                "site_code": "site-9",
                "name": "T",
                "aperture_m": 1.0,
                "focal_ratio": 8.0,
                "mount_type": "fork",
                "status": "operational",
            }
        ],
        "sites": [site_row("site-9")],
    }
    report = imp(store, sections)
    assert report["failures"] == [] and report["applied"] == 2
    # A dangling reference is a row failure, never a traceback.
    sections = {
        "telescopes": [
            {
                "code": "tel-x",
                "site_code": "ghost",
                "name": "T",
                "aperture_m": 1.0,
                "focal_ratio": 8.0,
                "mount_type": "fork",
            }
        ]
    }
    report = imp(store, sections)
    assert report["failures"][0]["error"] == "site_not_found"  # type: ignore[index]


def test_malformed_rows_never_traceback(store: Store) -> None:
    """Fuzz-ish: mutated rows always yield typed row failures or success."""
    import random

    rng = random.Random(20261222)  # noqa: S311 - seeded fuzz
    junk: list[object] = [None, True, 3.5, [], {}, "", "x" * 5000, -1, 10**30, ["a"], {"b": 1}]
    rows: list[object] = []
    for index in range(120):
        row = site_row(f"s{index}")
        for _ in range(rng.randint(1, 3)):
            row[rng.choice([*list(row), "bogus"])] = rng.choice(junk)
        rows.append(row)
    rows.extend(junk)
    report = imp(store, {"sites": rows}, skip_invalid=True)
    assert report["applied"] + len(report["failures"]) == len(rows)  # type: ignore[arg-type]
    for failure in report["failures"]:  # type: ignore[union-attr]
        assert failure["error"] and failure["message"]


def test_malformed_csv_rows_are_row_failures(store: Store, tmp_path: Path) -> None:
    header = ",".join(ENTITY_MAP["sites"].columns)
    text = (
        f"{header}\n"
        "ok,Ok,,1,2,100,UTC,active,\n"
        "short,OnlyTwo\n"
        "badlat,Bad,,north,2,100,UTC,active,\n"
        "\n"
    )
    path = tmp_path / "sites.csv"
    path.write_text(text)
    report, _kind, code = import_data(
        store, actor=ACTOR, path=str(path), input_format="csv", entity="sites", skip_invalid=True
    )
    assert code == 1 and report["applied"] == 1
    errors = [failure["error"] for failure in report["failures"]]  # type: ignore[union-attr]
    assert errors == ["csv_row_arity", "invalid_number"]


def test_entity_registry_dependency_order() -> None:
    names = [spec.name for spec in ENTITIES]
    assert names.index("sites") < names.index("telescopes") < names.index("instruments")
    assert names.index("institutions") < names.index("investigators")
    assert names.index("cycles") < names.index("proposals")
    assert names.index("instruments") < names.index("calibration_plans")
    for spec in ENTITIES:
        assert spec.columns[0] == "code" and spec.columns[-1] == "status"
        assert spec.initial_status == spec.statuses[0]
