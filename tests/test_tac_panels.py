"""TAC panels: scope, membership, chair rules, declared conflicts."""

from astrovault.cycles import create_cycle, set_cycle_status
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.proposals import add_co_investigator, create_proposal, submit_proposal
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
from tests.conftest import ACTOR, make_institution, make_investigator, raises_code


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
    create_cycle(
        store,
        actor=ACTOR,
        code="cycle-2027a",
        name="2027A",
        starts_on="2027-02-01",
        ends_on="2027-07-31",
        min_reviews=2,
        max_requested_hours="100",
    )
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="open")
    create_proposal(
        store,
        actor=ACTOR,
        code="prop-1",
        cycle_code="cycle-2027a",
        pi_code="pi-1",
        title="Transits",
        abstract="We observe.",
        science_category="exoplanets",
        requested_hours="40",
    )
    add_co_investigator(store, actor=ACTOR, proposal_code="prop-1", investigator_code="co-1")
    submit_proposal(store, actor=ACTOR, code="prop-1")


def seed_panel(store: Store, *, activate: bool = True, category: str | None = "exoplanets") -> None:
    create_panel(
        store,
        actor=ACTOR,
        code="panel-exo",
        cycle_code="cycle-2027a",
        name="Exoplanets panel",
        chair_code="chair-1",
        science_category=category,
    )
    for code in ("rev-1", "rev-2", "rev-3", "pi-1"):
        add_panel_member(store, actor=ACTOR, panel_code="panel-exo", investigator_code=code)
    if activate:
        set_panel_status(store, actor=ACTOR, code="panel-exo", status="active")


def test_panel_creation_chair_membership_and_activation(store: Store) -> None:
    seed_tac(store)
    seed_panel(store, activate=False)
    panel = get_panel(store, "panel-exo")
    assert panel["status"] == "forming" and panel["science_category"] == "exoplanets"
    members, total = list_panel_members(store, "panel-exo")
    assert total == 5
    assert members[0]["investigator_code"] == "chair-1" and members[0]["role"] == "chair"
    with raises_code(ConflictError, "panel_exists"):
        create_panel(
            store,
            actor=ACTOR,
            code="panel-exo",
            cycle_code="cycle-2027a",
            name="Again",
            chair_code="rev-1",
        )
    with raises_code(ConflictError, "panel_member_exists"):
        add_panel_member(store, actor=ACTOR, panel_code="panel-exo", investigator_code="rev-1")
    with raises_code(ConflictError, "panel_chair_exists"):
        add_panel_member(
            store, actor=ACTOR, panel_code="panel-exo", investigator_code="co-1", role="chair"
        )
    set_panel_status(store, actor=ACTOR, code="panel-exo", status="active")
    rows, total = list_panels(store)
    assert total == 1 and rows[0]["code"] == "panel-exo"
    set_panel_status(store, actor=ACTOR, code="panel-exo", status="dissolved")
    with raises_code(StateError, "panel_dissolved"):
        add_panel_member(store, actor=ACTOR, panel_code="panel-exo", investigator_code="co-1")
    with raises_code(StateError, "invalid_transition"):
        set_panel_status(store, actor=ACTOR, code="panel-exo", status="active")


def test_panel_activation_needs_two_members_and_live_chair(store: Store) -> None:
    seed_tac(store)
    create_panel(
        store,
        actor=ACTOR,
        code="panel-solo",
        cycle_code="cycle-2027a",
        name="Solo",
        chair_code="chair-1",
    )
    assert get_panel(store, "panel-solo")["science_category"] is None
    with raises_code(ConflictError, "panel_too_small"):
        set_panel_status(store, actor=ACTOR, code="panel-solo", status="active")
    with raises_code(NotFoundError, "cycle_not_found"):
        create_panel(
            store,
            actor=ACTOR,
            code="panel-ghost",
            cycle_code="nowhere",
            name="Ghost",
            chair_code="chair-1",
        )
    with raises_code(ValidationError, "invalid_choice"):
        create_panel(
            store,
            actor=ACTOR,
            code="panel-bad",
            cycle_code="cycle-2027a",
            name="Bad",
            chair_code="chair-1",
            science_category="alchemy",
        )


def test_member_removal_rules(store: Store) -> None:
    seed_tac(store)
    seed_panel(store)
    with raises_code(ConflictError, "panel_chair_removal"):
        remove_panel_member(store, actor=ACTOR, panel_code="panel-exo", investigator_code="chair-1")
    with raises_code(ConflictError, "panel_member_missing"):
        remove_panel_member(store, actor=ACTOR, panel_code="panel-exo", investigator_code="co-1")
    declare_conflict(
        store,
        actor=ACTOR,
        panel_code="panel-exo",
        investigator_code="rev-3",
        proposal_code="prop-1",
        reason="collaborator",
    )
    removed = remove_panel_member(
        store, actor=ACTOR, panel_code="panel-exo", investigator_code="rev-3"
    )
    assert removed["removed"] is True
    _rows, total = list_conflicts(store, "panel-exo")
    assert total == 0  # conflicts leave with the member


def test_declared_conflicts_and_blockers(store: Store) -> None:
    seed_tac(store)
    seed_panel(store)
    proposal = store.fetch("proposals", "prop-1", "proposal")
    assert reviewer_blockers(
        store, panel_code="panel-exo", proposal=proposal, reviewer_code="pi-1"
    ) == ["principal-investigator"]
    assert (
        reviewer_blockers(store, panel_code="panel-exo", proposal=proposal, reviewer_code="rev-1")
        == []
    )
    with raises_code(ValidationError, "conflict_target_required"):
        declare_conflict(
            store, actor=ACTOR, panel_code="panel-exo", investigator_code="rev-1", reason="x"
        )
    with raises_code(ValidationError, "conflict_target_required"):
        declare_conflict(
            store,
            actor=ACTOR,
            panel_code="panel-exo",
            investigator_code="rev-1",
            reason="x",
            institution_code="astro-inst",
            proposal_code="prop-1",
        )
    with raises_code(ConflictError, "panel_member_missing"):
        declare_conflict(
            store,
            actor=ACTOR,
            panel_code="panel-exo",
            investigator_code="co-1",
            reason="x",
            proposal_code="prop-1",
        )
    # Institution conflict matches the co-investigator's institution too.
    conflict = declare_conflict(
        store,
        actor=ACTOR,
        panel_code="panel-exo",
        investigator_code="rev-1",
        institution_code="other-inst",
        reason="former employer",
    )
    assert reviewer_blockers(
        store, panel_code="panel-exo", proposal=proposal, reviewer_code="rev-1"
    ) == ["declared-institution-conflict"]
    with raises_code(ConflictError, "member_conflict_exists"):
        declare_conflict(
            store,
            actor=ACTOR,
            panel_code="panel-exo",
            investigator_code="rev-1",
            institution_code="other-inst",
            reason="again",
        )
    declare_conflict(
        store,
        actor=ACTOR,
        panel_code="panel-exo",
        investigator_code="rev-2",
        proposal_code="prop-1",
        reason="competing proposal",
    )
    assert reviewer_blockers(
        store, panel_code="panel-exo", proposal=proposal, reviewer_code="rev-2"
    ) == ["declared-proposal-conflict"]
    rows, total = list_conflicts(store, "panel-exo")
    assert total == 2 and rows[0]["id"] == conflict["id"]
    removed = remove_conflict(store, actor=ACTOR, conflict_id=int(conflict["id"]))
    assert removed["removed"] is True
    assert (
        reviewer_blockers(store, panel_code="panel-exo", proposal=proposal, reviewer_code="rev-1")
        == []
    )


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
        assert store.schema_version() == 11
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
