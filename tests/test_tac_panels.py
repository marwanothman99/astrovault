"""TAC panels: scope, membership, chair rules, declared conflicts."""

from astrovault.cycles import set_cycle_status
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.proposals import add_co_investigator, submit_proposal
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from astrovault.tac_panels import (
    add_panel_member,
    create_panel,
    declare_conflict,
    get_panel,
    list_conflicts,
    list_panel_members,
    list_panels,
    remove_conflict,
    remove_panel_member,
    reviewer_blockers,
    set_panel_status,
)
from tests.conftest import ACTOR, make_institution, make_investigator, make_proposal, raises_code
from tests.test_proposals import seed_cycle


def seed_tac(store: Store) -> None:
    """Two institutions, PI/co-I, three reviewers, open cycle, proposal."""
    make_institution(store)
    make_institution(store, "other-inst", name="Other Institute")
    people = (
        ("pi-1", "astro-inst", "principal-investigator"),
        ("co-1", "other-inst", "co-investigator"),
        ("chair-1", "astro-inst", "observer"),
        ("rev-1", "astro-inst", "observer"),
        ("rev-2", "other-inst", "observer"),
        ("rev-3", "astro-inst", "observer"),
    )
    for code, institution, role in people:
        make_investigator(store, code, institution_code=institution, role=role)
    seed_cycle(store)
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="open")
    make_proposal(store)
    add_co_investigator(store, actor=ACTOR, proposal_code="prop-1", investigator_code="co-1")
    submit_proposal(store, actor=ACTOR, code="prop-1")


def seed_panel(store: Store, *, activate: bool = True, category: str | None = "exoplanets") -> None:
    make_panel(store, science_category=category)
    for code in ("rev-1", "rev-2", "rev-3", "pi-1"):
        add_member(store, code)
    if activate:
        set_panel_status(store, actor=ACTOR, code="panel-exo", status="active")


def make_panel(store: Store, code: str = "panel-exo", **overrides: object) -> dict:
    """Create a panel with TAC defaults; overrides state what varies."""
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "cycle_code": "cycle-2027a",
        "name": "Exoplanets panel",
        "chair_code": "chair-1",
        "science_category": "exoplanets",
    }
    kwargs.update(overrides)
    return create_panel(store, **kwargs)  # type: ignore[arg-type]


def add_member(store: Store, investigator: str, **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": "panel-exo",
        "investigator_code": investigator,
    }
    kwargs.update(overrides)
    return add_panel_member(store, **kwargs)  # type: ignore[arg-type]


def declare(store: Store, investigator: str, **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": "panel-exo",
        "investigator_code": investigator,
        "reason": "declared",
    }
    kwargs.update(overrides)
    return declare_conflict(store, **kwargs)  # type: ignore[arg-type]


def blockers(store: Store, reviewer: str) -> list[str]:
    proposal = store.fetch("proposals", "prop-1", "proposal")
    return reviewer_blockers(
        store, panel_code="panel-exo", proposal=proposal, reviewer_code=reviewer
    )


def test_panel_creation_chair_membership_and_activation(tac_store: Store) -> None:
    seed_panel(tac_store, activate=False)
    panel = get_panel(tac_store, "panel-exo")
    assert panel["status"] == "forming" and panel["science_category"] == "exoplanets"
    members, total = list_panel_members(tac_store, "panel-exo")
    assert total == 5
    assert members[0]["investigator_code"] == "chair-1" and members[0]["role"] == "chair"
    with raises_code(ConflictError, "panel_exists"):
        make_panel(tac_store, name="Again", chair_code="rev-1")
    with raises_code(ConflictError, "panel_member_exists"):
        add_member(tac_store, "rev-1")
    with raises_code(ConflictError, "panel_chair_exists"):
        add_member(tac_store, "co-1", role="chair")
    set_panel_status(tac_store, actor=ACTOR, code="panel-exo", status="active")
    rows, total = list_panels(tac_store)
    assert total == 1 and rows[0]["code"] == "panel-exo"
    set_panel_status(tac_store, actor=ACTOR, code="panel-exo", status="dissolved")
    with raises_code(StateError, "panel_dissolved"):
        add_member(tac_store, "co-1")
    with raises_code(StateError, "invalid_transition"):
        set_panel_status(tac_store, actor=ACTOR, code="panel-exo", status="active")


def test_panel_activation_needs_two_members_and_live_chair(tac_store: Store) -> None:
    make_panel(tac_store, "panel-solo", name="Solo", science_category=None)
    assert get_panel(tac_store, "panel-solo")["science_category"] is None
    with raises_code(ConflictError, "panel_too_small"):
        set_panel_status(tac_store, actor=ACTOR, code="panel-solo", status="active")
    with raises_code(NotFoundError, "cycle_not_found"):
        make_panel(tac_store, "panel-ghost", cycle_code="nowhere", name="Ghost")
    with raises_code(ValidationError, "invalid_choice"):
        make_panel(tac_store, "panel-bad", name="Bad", science_category="alchemy")


def test_member_removal_rules(tac_store: Store) -> None:
    seed_panel(tac_store)
    with raises_code(ConflictError, "panel_chair_removal"):
        remove_panel_member(tac_store, actor=ACTOR, code="panel-exo", investigator_code="chair-1")
    with raises_code(ConflictError, "panel_member_missing"):
        remove_panel_member(tac_store, actor=ACTOR, code="panel-exo", investigator_code="co-1")
    declare(tac_store, "rev-3", proposal_code="prop-1", reason="collaborator")
    removed = remove_panel_member(
        tac_store, actor=ACTOR, code="panel-exo", investigator_code="rev-3"
    )
    assert removed["removed"] is True
    _rows, total = list_conflicts(tac_store, panel_code="panel-exo")
    assert total == 0  # conflicts leave with the member


def test_declared_conflicts_and_blockers(tac_store: Store) -> None:
    seed_panel(tac_store)
    assert blockers(tac_store, "pi-1") == ["principal-investigator"]
    assert blockers(tac_store, "rev-1") == []
    with raises_code(ValidationError, "conflict_target_required"):
        declare(tac_store, "rev-1", reason="x")
    with raises_code(ValidationError, "conflict_target_required"):
        declare(tac_store, "rev-1", institution_code="astro-inst", proposal_code="prop-1")
    with raises_code(ConflictError, "panel_member_missing"):
        declare(tac_store, "co-1", proposal_code="prop-1")
    # Institution conflict matches the co-investigator's institution too.
    declared = declare(tac_store, "rev-1", institution_code="other-inst", reason="former employer")
    assert blockers(tac_store, "rev-1") == ["declared-institution-conflict"]
    with raises_code(ConflictError, "member_conflict_exists"):
        declare(tac_store, "rev-1", institution_code="other-inst", reason="again")
    declare(tac_store, "rev-2", proposal_code="prop-1", reason="competing proposal")
    assert blockers(tac_store, "rev-2") == ["declared-proposal-conflict"]
    rows, total = list_conflicts(tac_store, panel_code="panel-exo")
    assert total == 2 and rows[0]["id"] == declared["id"]
    removed = remove_conflict(tac_store, actor=ACTOR, conflict_id=int(declared["id"]))
    assert removed["removed"] is True
    assert blockers(tac_store, "rev-1") == []


def test_migration_11_upgrades_schema_10_database(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A schema-10 database gains TAC/LTP/rights; defaults backfill."""
    from tests.conftest import store_at_latest, store_at_schema, table_names

    path = tmp_path / "v10.db"
    with store_at_schema(path, monkeypatch, 10) as store:
        assert store.schema_version() == 10
        assert "tac_panels" not in table_names(store)
        # Insert as schema 10 knew these rows: no proprietary_months
        # on cycles and no program_code on proposals yet.
        store.conn.execute(
            "INSERT INTO institutions(code, name, status, created_at, updated_at) "
            "VALUES ('astro-inst', 'Institute', 'active', 't', 't')"
        )
        store.conn.execute(
            "INSERT INTO investigators(code, institution_code, full_name, email, "
            "role, status, created_at, updated_at) VALUES ('pi-1', 'astro-inst', "
            "'Pat', 'pi-1@example.org', 'principal-investigator', 'active', 't', 't')"
        )
        store.conn.execute(
            "INSERT INTO observing_cycles(code, name, starts_on, ends_on, status, "
            "min_reviews, max_requested_minutes, created_at, updated_at) VALUES "
            "('cycle-2027a', '2027A', '2027-02-01', '2027-07-31', 'open', 2, "
            "6000, 't', 't')"
        )
        store.conn.execute(
            "INSERT INTO proposals(code, cycle_code, pi_code, title, abstract, "
            "science_category, requested_minutes, status, created_at, updated_at) "
            "VALUES ('prop-1', 'cycle-2027a', 'pi-1', 'Transits', 'x', "
            "'exoplanets', 2400, 'submitted', 't', 't')"
        )
    with store_at_latest(path, monkeypatch) as store:
        assert store.schema_version() == LATEST_VERSION
        assert {
            "tac_panels",
            "panel_members",
            "member_conflicts",
            "review_assignments",
            "panel_recommendations",
            "research_programs",
            "data_rights_extensions",
        } <= table_names(store)
        cycle = store.fetch("observing_cycles", "cycle-2027a", "cycle")
        assert cycle["proprietary_months"] == 12
        proposal = store.fetch("proposals", "prop-1", "proposal")
        assert proposal["program_code"] is None
