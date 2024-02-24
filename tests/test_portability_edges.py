"""Edge branches: validation kinds, status replay paths, CLI spec guards."""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

from astrovault import instruments, people
from astrovault.cli_common import Command
from astrovault.errors import StateError, ValidationError
from astrovault.portability_export import export_data
from astrovault.portability_import import import_data, import_sections, parse_csv, read_input
from astrovault.portability_rows import check_references, coerce_csv, validate_row, validate_value
from astrovault.portability_specs import ENTITY_MAP, Field
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_portability import seed_rich


def test_command_spec_permission_guards() -> None:
    with pytest.raises(ValueError, match="unknown permission"):
        Command("x", "x", lambda store: None, permission="everything")
    with pytest.raises(ValueError, match="must declare"):
        Command("x", "x", lambda store: None, mutating=False, permission="admin")


def test_instrument_status_setter(store: Store) -> None:
    instruments.create_instrument(store, actor=ACTOR, code="cam", name="Cam", kind="imager")
    with raises_code(StateError, "instrument_mount_is_explicit", 1):
        instruments.set_instrument_status(store, actor=ACTOR, code="cam", status="mounted")
    row = instruments.set_instrument_status(store, actor=ACTOR, code="cam", status="retired")
    assert row["status"] == "retired"


def test_export_edges(store: Store, tmp_path: Path) -> None:
    with raises_code(ValidationError, "csv_single_entity", 2):
        export_data(store, actor=ACTOR, output_format="csv", entity="sites,telescopes")
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(Exception) as caught:
        export_data(store, actor=ACTOR, output=str(blocker / "out.json"))
    assert caught.value.code == "export_unwritable"  # type: ignore[attr-defined]


def test_import_input_edges(store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        sys,
        "stdin",
        io.StringIO('{"format": "astrovault-bundle",' ' "format_version": 1, "entities": {}}'),
    )
    assert "astrovault-bundle" in read_input("-")
    binary = tmp_path / "bin.json"
    binary.write_bytes(b"\xff\xfe{}")
    with raises_code(ValidationError, "import_not_text", 2):
        read_input(str(binary))
    with raises_code(ValidationError, "invalid_format", 2):
        import_data(store, actor=ACTOR, path="x", input_format="yaml")
    with raises_code(ValidationError, "entity_required", 2):
        import_data(store, actor=ACTOR, path="x", input_format="csv")
    with raises_code(ValidationError, "json_bundle_only", 2):
        import_data(store, actor=ACTOR, path="x", entity="sites")


def test_csv_structure_error(store: Store) -> None:
    import csv as csv_module

    previous = csv_module.field_size_limit(4)
    try:
        header = ",".join(ENTITY_MAP["sites"].columns)
        with raises_code(ValidationError, "malformed_csv", 2):
            parse_csv(ENTITY_MAP["sites"], f"{header}\nlonger-than-four,rest\n")
    finally:
        csv_module.field_size_limit(previous)


def test_row_validation_edges(store: Store) -> None:
    with raises_code(ValidationError, "invalid_integer", 2):
        coerce_csv(Field("n", "int"), "three")
    with raises_code(ValidationError, "invalid_number", 2):
        coerce_csv(Field("n", "float"), "inf")
    with raises_code(ValidationError, "invalid_field_type", 2):
        validate_value(Field("n", "mystery"), "x")
    cycle = {
        "code": "c1",
        "name": "C",
        "starts_on": "2027-02-01",
        "ends_on": "2027-01-01",
        "max_requested_minutes": 60,
    }
    with raises_code(ValidationError, "invalid_date_range", 2):
        validate_row(ENTITY_MAP["cycles"], cycle)
    plan = {
        "code": "p1",
        "instrument_code": "cam",
        "kind": "flat",
        "cadence": "nightly",
        "required_count": 1,
        "exposure_ms": 1,
        "valid_from": "2027-02-01",
        "valid_until": "2027-01-01",
    }
    with raises_code(ValidationError, "invalid_date_range", 2):
        validate_row(ENTITY_MAP["calibration_plans"], plan)
    target = {"code": "t1", "name": "Scope", "ra_deg": 360.0, "dec_deg": 0.0, "object_type": "star"}
    with raises_code(ValidationError, "out_of_range", 2):
        validate_row(ENTITY_MAP["targets"], target)
    for status, telescope in (("mounted", None), ("available", "tel-1")):
        row = {
            "code": "i1",
            "name": "I",
            "kind": "imager",
            "status": status,
            "telescope_code": telescope,
        }
        with raises_code(
            ValidationError,
            "mount_without_telescope" if status == "mounted" else "telescope_without_mount",
            2,
        ):
            validate_row(ENTITY_MAP["instruments"], row)


def test_update_reference_and_unique_checks(store: Store) -> None:
    seed_rich(store)
    telescope = {
        "code": "tel-1",
        "site_code": "ghost",
        "name": "Scope",
        "aperture_m": 1.0,
        "focal_ratio": 8.0,
        "mount_type": "fork",
        "status": "operational",
    }
    report = import_sections(
        store, actor=ACTOR, sections={"telescopes": [telescope]}, source="t", update_existing=True
    )
    assert report["failures"][0]["error"] == "reference_not_found"  # type: ignore[index]
    investigator = {
        "code": "pi-2",
        "institution_code": "inst",
        "full_name": "Copy",
        "email": "pat@example.org",
        "role": "observer",
        "status": "active",
    }
    people.create_investigator(
        store,
        actor=ACTOR,
        code="pi-2",
        institution_code="inst",
        full_name="Copy",
        email="copy@example.org",
    ) if False else None
    # Institution is suspended in the seed; create via import then clash on update.
    import_sections(
        store,
        actor=ACTOR,
        sections={"investigators": [{**investigator, "email": "copy@example.org"}]},
        source="t",
        skip_invalid=True,
    )
    with pytest.raises(Exception) as caught:
        check_references(
            store,
            ENTITY_MAP["investigators"],
            validate_row(ENTITY_MAP["investigators"], investigator),
        )
    assert caught.value.code == "email_taken"  # type: ignore[attr-defined]
    with pytest.raises(Exception) as caught:
        check_references(
            store,
            ENTITY_MAP["actors"],
            validate_row(
                ENTITY_MAP["actors"],
                {"code": "other", "name": "Root", "role": "operator", "status": "active"},
            ),
        )
    assert caught.value.code == "actor_name_exists"  # type: ignore[attr-defined]
    proposal = {
        "code": "prop-1",
        "cycle_code": "cyc",
        "pi_code": "pi-1",
        "title": "T",
        "science_category": "stellar",
        "requested_minutes": 999_999,
        "status": "submitted",
    }
    with pytest.raises(Exception) as caught:
        check_references(
            store, ENTITY_MAP["proposals"], validate_row(ENTITY_MAP["proposals"], proposal)
        )
    assert caught.value.code == "exceeds_cycle_cap"  # type: ignore[attr-defined]


def test_status_replay_paths(store: Store) -> None:
    seed_rich(store)
    # Multi-step path: maintenance telescope back via operational is one step;
    # instrument mounted -> retired unmounts first, then transitions.
    instrument = {
        "code": "cam-1",
        "name": "Camera",
        "kind": "imager",
        "status": "retired",
        "telescope_code": None,
    }
    report = import_sections(
        store, actor=ACTOR, sections={"instruments": [instrument]}, source="t", update_existing=True
    )
    assert report["failures"] == []
    assert instruments.get_instrument(store, "cam-1")["status"] == "retired"
    # Retired -> mounted is unreachable.
    instrument = {**instrument, "status": "mounted", "telescope_code": "tel-1"}
    report = import_sections(
        store, actor=ACTOR, sections={"instruments": [instrument]}, source="t", update_existing=True
    )
    assert report["failures"][0]["error"] == "status_unreachable"  # type: ignore[index]
    # Proposals have no generic setter; direct status setting is refused.
    with raises_code(ValidationError, "status_unreachable", 2):
        ENTITY_MAP["proposals"].status_setter(store, actor=ACTOR, code="prop-1", status="accepted")


def test_instrument_remount_and_maintenance_to_mounted(store: Store) -> None:
    seed_rich(store)
    telescopes_row = {
        "code": "tel-2",
        "site_code": "cerro",
        "name": "Second",
        "aperture_m": 1.0,
        "focal_ratio": 8.0,
        "mount_type": "fork",
        "status": "operational",
    }
    import_sections(store, actor=ACTOR, sections={"telescopes": [telescopes_row]}, source="t")
    instrument = {
        "code": "cam-1",
        "name": "Camera",
        "kind": "imager",
        "status": "mounted",
        "telescope_code": "tel-2",
    }
    report = import_sections(
        store, actor=ACTOR, sections={"instruments": [instrument]}, source="t", update_existing=True
    )
    assert report["failures"] == []
    assert instruments.get_instrument(store, "cam-1")["telescope_code"] == "tel-2"
    # Same mount again is a no-op; maintenance -> mounted walks back via available.
    report = import_sections(
        store, actor=ACTOR, sections={"instruments": [instrument]}, source="t", update_existing=True
    )
    assert report["failures"] == []
    instruments.unmount_instrument(store, actor=ACTOR, code="cam-1")
    instruments.set_instrument_status(store, actor=ACTOR, code="cam-1", status="maintenance")
    report = import_sections(
        store, actor=ACTOR, sections={"instruments": [instrument]}, source="t", update_existing=True
    )
    assert report["failures"] == []
    assert instruments.get_instrument(store, "cam-1")["status"] == "mounted"


def test_proposal_withdrawn_and_noop_status(store: Store) -> None:
    seed_rich(store)
    proposal = {
        "code": "prop-2",
        "cycle_code": "cyc",
        "pi_code": "pi-1",
        "title": "T2",
        "abstract": "A",
        "science_category": "stellar",
        "requested_minutes": 60,
        "status": "withdrawn",
    }
    report = import_sections(store, actor=ACTOR, sections={"proposals": [proposal]}, source="t")
    assert report["failures"] == []
    # Re-import as update with the same status: no transition attempted.
    report = import_sections(
        store, actor=ACTOR, sections={"proposals": [proposal]}, source="t", update_existing=True
    )
    assert report["failures"] == []


def test_memory_store_opens() -> None:
    with Store(":memory:") as store:
        assert store.schema_version() == 7


def test_remaining_validation_branches(store: Store) -> None:
    from astrovault.portability_status import _transition_path

    with raises_code(ValidationError, "invalid_field_type", 2):
        validate_value(Field("n", "int"), "three")
    assert ENTITY_MAP["sites"].field_map["latitude_deg"].kind == "float"
    check_references(
        store,
        ENTITY_MAP["actors"],
        validate_row(
            ENTITY_MAP["actors"],
            {"code": "new", "name": "New", "role": "operator", "status": "active"},
        ),
    )
    transitions = ENTITY_MAP["instruments"].transitions
    assert _transition_path(transitions, "mounted", "retired") == ["available", "retired"]
    assert _transition_path(transitions, "retired", "available") is None
