"""Stored constraint profiles: defaults, exact tenths, revision rules."""

from pathlib import Path

import pytest

from astrovault import constraints
from astrovault.errors import NotFoundError, StateError, ValidationError
from astrovault.proposals import create_proposal, get_proposal, list_proposals, withdraw_proposal
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_proposals import seed_cycle, seed_people, seed_proposal


@pytest.fixture()
def seeded(store: Store) -> Store:
    seed_people(store)
    seed_cycle(store)
    return store


def _create(store: Store, code: str = "prop-1", **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "cycle_code": "cycle-2027a",
        "pi_code": "pi-1",
        "title": "Transits",
        "abstract": "We observe.",
        "science_category": "exoplanets",
        "requested_hours": "40",
    }
    kwargs.update(overrides)
    return create_proposal(store, **kwargs)  # type: ignore[arg-type]


def test_defaults_applied_and_formatted(seeded: Store) -> None:
    row = _create(seeded)
    assert row["min_altitude_tenths"] == 200 and row["min_altitude_deg"] == "20"
    assert row["max_airmass_tenths"] == 20 and row["max_airmass"] == "2"
    assert row["max_moon_illumination_percent"] == 100
    assert row["min_moon_separation_tenths"] == 0 and row["min_moon_separation_deg"] == "0"
    assert row["twilight_level"] == "astronomical"
    payload = constraints.get_proposal_constraints(seeded, "prop-1")
    assert payload["min_altitude_deg"] == 20.0
    assert payload["max_airmass"] == 2.0
    assert payload["twilight_level"] == "astronomical"
    listed, total = list_proposals(seeded)
    assert total == 1 and listed[0]["max_airmass"] == "2"
    assert get_proposal(seeded, "prop-1")["min_altitude_deg"] == "20"


def test_explicit_decimal_text_stored_as_exact_tenths(seeded: Store) -> None:
    row = _create(
        seeded,
        min_altitude_deg="25.5",
        max_airmass="1.8",
        max_moon_illumination_percent=60,
        min_moon_separation_deg="30",
        twilight_level="nautical",
    )
    assert row["min_altitude_tenths"] == 255 and row["min_altitude_deg"] == "25.5"
    assert row["max_airmass_tenths"] == 18 and row["max_airmass"] == "1.8"
    assert row["min_moon_separation_tenths"] == 300
    profile = constraints.profile_from_row(row)
    assert profile.min_altitude_deg == 25.5
    assert profile.max_airmass == 1.8
    assert profile.depression_deg == 12.0


def test_exact_tenths_spelling_for_import(seeded: Store) -> None:
    row = _create(seeded, min_altitude_tenths=333, max_airmass_tenths=15)
    assert row["min_altitude_deg"] == "33.3" and row["max_airmass"] == "1.5"


def test_fractional_tenths_and_ambiguity_refused(seeded: Store) -> None:
    with raises_code(ValidationError, "fractional_tenths", 2):
        _create(seeded, max_airmass="1.25")
    with raises_code(ValidationError, "ambiguous_quantity", 2):
        _create(seeded, min_altitude_deg="20", min_altitude_tenths=200)
    with raises_code(ValidationError, "out_of_range", 2):
        _create(seeded, min_altitude_deg="91")
    with raises_code(ValidationError, "out_of_range", 2):
        _create(seeded, max_airmass="0.9")
    with raises_code(ValidationError, "out_of_range", 2):
        _create(seeded, max_moon_illumination_percent=101)
    with raises_code(ValidationError, "invalid_choice", 2):
        _create(seeded, twilight_level="dusk")


def test_partial_revision_audited(seeded: Store) -> None:
    seed_proposal(seeded)
    payload = constraints.set_proposal_constraints(
        seeded, actor=ACTOR, proposal_code="prop-1", max_airmass="1.5", twilight_level="civil"
    )
    assert payload["max_airmass_tenths"] == 15
    assert payload["min_altitude_tenths"] == 200  # untouched fields keep values
    assert payload["twilight_level"] == "civil"
    audit = seeded.query("SELECT detail FROM audit_log WHERE action = 'proposal.set_constraints'")
    assert len(audit) == 1 and "max_airmass_tenths" in audit[0]["detail"]


def test_revision_refusals(seeded: Store) -> None:
    seed_proposal(seeded)
    with raises_code(ValidationError, "no_constraints_given", 2):
        constraints.set_proposal_constraints(seeded, actor=ACTOR, proposal_code="prop-1")
    with raises_code(NotFoundError, "proposal_not_found", 1):
        constraints.set_proposal_constraints(
            seeded, actor=ACTOR, proposal_code="ghost", max_airmass="1.5"
        )
    with raises_code(NotFoundError, "proposal_not_found", 1):
        constraints.get_proposal_constraints(seeded, "ghost")
    withdraw_proposal(seeded, actor=ACTOR, code="prop-1")
    with raises_code(StateError, "proposal_closed", 1):
        constraints.set_proposal_constraints(
            seeded, actor=ACTOR, proposal_code="prop-1", max_airmass="1.5"
        )


def test_migration_8_defaults_existing_proposals(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A schema-7 database upgrades: old proposals gain network defaults."""
    import astrovault.store as store_module
    from astrovault.schema import LATEST_VERSION, MIGRATIONS

    path = tmp_path / "v07.db"
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS[:7])
    monkeypatch.setattr(store_module, "LATEST_VERSION", 7)
    with Store(path) as store:
        seed_people(store)
        seed_cycle(store)
        # Insert as schema 7 knew proposals: no constraint columns exist.
        store.conn.execute(
            "INSERT INTO proposals(code, cycle_code, pi_code, title, abstract, "
            "science_category, requested_minutes, status, created_at, updated_at) "
            "VALUES ('old-1', 'cycle-2027a', 'pi-1', 'Old', '', 'stellar', 600, "
            "'draft', 't', 't')"
        )
        assert store.schema_version() == 7
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS)
    monkeypatch.setattr(store_module, "LATEST_VERSION", LATEST_VERSION)
    with Store(path) as store:
        assert store.schema_version() == LATEST_VERSION
        payload = constraints.get_proposal_constraints(store, "old-1")
        assert payload["min_altitude_tenths"] == 200
        assert payload["twilight_level"] == "astronomical"
