"""Classification projects, subjects, consensus, expert review."""

import pytest

from astrovault import classification_projects as projects
from astrovault import classifications, errors, releases, subjects
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.registry_common import Page
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, raises_code
from tests.test_products import product


def make_project(store: Store, code: str = "galaxies", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "name": "Galaxy Zoo",
        "source_description": "DR1 image cutouts",
        "question": "What shape is this galaxy?",
        "options": ["spiral=Spiral", "elliptical", "irregular"],
        "retirement_count": 3,
        "consensus_threshold_bps": 6667,
    }
    return call_with(store, projects.create_project, defaults, overrides)


def make_subject(store: Store, code: str = "subj-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "project_code": "galaxies",
        "image_reference": f"images/{code}.png",
    }
    return call_with(store, subjects.create_subject, defaults, overrides)


def active_project(store: Store, code: str = "galaxies", **overrides: object) -> dict:
    make_project(store, code, **overrides)
    return projects.set_project_status(store, actor=ACTOR, code=code, status="active")


def classify(
    store: Store,
    subject: str,
    classifier: str,
    answer: str,
    *,
    actor: str = ACTOR,
    weight: int = 1,
) -> dict:
    return classifications.record_classification(
        store,
        actor=actor,
        subject_code=subject,
        classifier_id=classifier,
        answer=answer,
        weight=weight,
    )


def test_create_project_options_and_validation(store: Store) -> None:
    created = make_project(store)
    assert created["status"] == "draft" and created["subject_count"] == 0
    assert [row["option_code"] for row in created["options"]] == [
        "spiral",
        "elliptical",
        "irregular",
    ]
    assert created["options"][0]["label"] == "Spiral"
    assert created["options"][1]["label"] == "elliptical"
    assert projects.get_project(store, "galaxies")["question"].endswith("?")
    rows, total = projects.list_projects(store, page=Page(search="Galaxy"))
    assert total == 1 and rows[0]["code"] == "galaxies"
    with raises_code(ConflictError, "classification_project_exists"):
        make_project(store)
    with raises_code(NotFoundError, "project_not_found"):
        projects.get_project(store, "ghost")
    cases = [
        ({"options": None}, "options_required"),
        ({"options": ["only"]}, "options_required"),
        ({"options": ["aa", "aa"]}, "duplicate_option"),
        ({"options": ["Bad Code", "ok"]}, "invalid_code"),
        ({"options": ["aa=", "bb"]}, "blank_field"),
        ({"options": [1, "bb"]}, "invalid_option"),
        ({"options": [f"opt-{i}" for i in range(51)]}, "too_many_options"),
        ({"retirement_count": 0}, "out_of_range"),
        ({"retirement_count": 1001}, "out_of_range"),
        ({"consensus_threshold_bps": 0}, "out_of_range"),
        ({"consensus_threshold_bps": 10_001}, "out_of_range"),
        ({"question": " "}, "blank_field"),
        ({"release_code": "ghost"}, "release_not_found"),
    ]
    for index, (overrides, code) in enumerate(cases):
        with pytest.raises((ValidationError, NotFoundError)) as caught:
            make_project(store, f"bad-{index}", **overrides)
        assert caught.value.code == code, overrides


def test_project_release_link_and_list_filter(store: Store) -> None:
    releases.create_release(store, actor=ACTOR, code="dr1", name="Release", version_label="DR1")
    linked = make_project(store, release_code="dr1")
    assert linked["release_code"] == "dr1"
    make_project(store, "other")
    rows, total = projects.list_projects(store, release_code="dr1")
    assert total == 1 and rows[0]["code"] == "galaxies"
    with raises_code(NotFoundError, "release_not_found"):
        projects.list_projects(store, release_code="ghost")


def test_add_option_only_in_draft(store: Store) -> None:
    make_project(store)
    added = projects.add_project_option(
        store, actor=ACTOR, code="galaxies", option="merger", label="Merger"
    )
    assert added["sort_order"] == 3 and added["label"] == "Merger"
    plain = projects.add_project_option(store, actor=ACTOR, code="galaxies", option="edge-on")
    assert plain["label"] == "edge on"
    with raises_code(ConflictError, "option_exists"):
        projects.add_project_option(store, actor=ACTOR, code="galaxies", option="merger")
    projects.set_project_status(store, actor=ACTOR, code="galaxies", status="active")
    with raises_code(StateError, "project_not_draft"):
        projects.add_project_option(store, actor=ACTOR, code="galaxies", option="late")
    make_project(store, "full", options=[f"opt-{i}" for i in range(50)])
    with raises_code(ValidationError, "too_many_options"):
        projects.add_project_option(store, actor=ACTOR, code="full", option="one-more")


def test_project_status_and_completion_guard(store: Store) -> None:
    make_project(store)
    make_subject(store)
    with raises_code(StateError, "invalid_transition"):
        projects.set_project_status(store, actor=ACTOR, code="galaxies", status="paused")
    projects.set_project_status(store, actor=ACTOR, code="galaxies", status="active")
    with raises_code(StateError, "project_has_open_subjects"):
        projects.set_project_status(store, actor=ACTOR, code="galaxies", status="completed")
    classify(store, "subj-1", "vol-1", "spiral")
    classify(store, "subj-1", "vol-2", "spiral")
    classify(store, "subj-1", "vol-3", "spiral")
    completed = projects.set_project_status(store, actor=ACTOR, code="galaxies", status="completed")
    assert completed["status"] == "completed"
    with raises_code(StateError, "project_not_active"):
        classify(store, "subj-1", "vol-4", "spiral")
    make_project(store, "empty")
    assert (
        projects.set_project_status(store, actor=ACTOR, code="empty", status="completed")["status"]
        == "completed"
    )


def test_subject_creation_rules(store: Store, run_with_target: Store) -> None:
    make_project(store)
    product(store, "prod-a")
    created = make_subject(store, product_code="prod-a")
    assert created["status"] == "unclassified" and created["is_gold"] == 0
    gold = make_subject(store, "gold-1", is_gold=True, gold_answer="spiral")
    assert gold["is_gold"] == 1 and gold["gold_answer"] == "spiral"
    assert subjects.get_subject(store, "gold-1")["created_by"] == ACTOR
    rows, total = subjects.list_subjects(store, project_code="galaxies", is_gold=1)
    assert total == 1 and rows[0]["code"] == "gold-1"
    rows, total = subjects.list_subjects(store, is_gold=0)
    assert total == 1 and rows[0]["code"] == "subj-1"
    rows, total = subjects.list_subjects(store, product_code="prod-a")
    assert total == 1
    with raises_code(NotFoundError, "project_not_found"):
        subjects.list_subjects(store, project_code="ghost")
    with raises_code(NotFoundError, "subject_not_found"):
        subjects.get_subject(store, "ghost")
    cases = [
        ({"is_gold": True}, "gold_answer_required"),
        ({"gold_answer": "spiral"}, "gold_answer_not_allowed"),
        ({"is_gold": True, "gold_answer": "square"}, "unknown_option"),
        ({"is_gold": "yes"}, "invalid_boolean"),
        ({"product_code": "ghost"}, "product_not_found"),
        ({"project_code": "ghost"}, "project_not_found"),
        ({"image_reference": " "}, "blank_field"),
    ]
    for index, (overrides, code) in enumerate(cases):
        with pytest.raises((ValidationError, NotFoundError)) as caught:
            make_subject(store, f"bad-{index}", **overrides)
        assert caught.value.code == code, overrides
    make_project(store, "done")
    projects.set_project_status(store, actor=ACTOR, code="done", status="completed")
    with raises_code(StateError, "project_completed"):
        make_subject(store, "late-1", project_code="done")


def test_consensus_boundary_exact_bps(store: Store) -> None:
    active_project(store)  # retirement 3, threshold 6667
    make_subject(store, "subj-a")
    first = classify(store, "subj-a", "vol-1", "spiral")
    assert first["subject_status"] == "in-progress" and first["consensus_bps"] == 10_000
    classify(store, "subj-a", "vol-2", "spiral")
    third = classify(store, "subj-a", "vol-3", "elliptical")
    # 2/3 floored is 6666 bps: below the 6667 threshold, no consensus.
    assert third["subject_status"] == "retired-no-consensus"
    assert third["consensus_bps"] == 6666 and third["consensus_answer"] is None
    detail = subjects.subject_consensus(store, "subj-a")
    assert detail["classifications"] == 3 and detail["remaining_classifications"] == 0
    tallies = {row["option_code"]: row for row in detail["options"]}  # type: ignore[union-attr]
    assert tallies["spiral"]["votes"] == 2 and tallies["spiral"]["share_bps"] == 6666
    assert tallies["irregular"]["votes"] == 0 and tallies["irregular"]["share_bps"] == 0
    # The same votes meet a 6666 threshold exactly.
    active_project(store, "lenient", retirement_count=3, consensus_threshold_bps=6666)
    make_subject(store, "subj-b", project_code="lenient")
    classify(store, "subj-b", "vol-1", "spiral")
    classify(store, "subj-b", "vol-2", "spiral")
    final = classify(store, "subj-b", "vol-3", "elliptical")
    assert final["subject_status"] == "consensus" and final["consensus_answer"] == "spiral"
    with raises_code(StateError, "subject_closed"):
        classify(store, "subj-b", "vol-4", "spiral")


def test_weighted_consensus_and_tie(store: Store) -> None:
    active_project(store, retirement_count=2, consensus_threshold_bps=7500)
    make_subject(store, "subj-w")
    classify(store, "subj-w", "expert-1", "spiral", weight=3)
    weighted = classify(store, "subj-w", "vol-1", "elliptical", weight=1)
    assert weighted["subject_status"] == "consensus" and weighted["consensus_bps"] == 7500
    active_project(store, "tied", retirement_count=2, consensus_threshold_bps=5000)
    make_subject(store, "subj-t", project_code="tied")
    classify(store, "subj-t", "vol-1", "spiral")
    tied = classify(store, "subj-t", "vol-2", "elliptical")
    assert tied["subject_status"] == "retired-no-consensus" and tied["consensus_bps"] == 5000


def test_classification_refusals(store: Store) -> None:
    make_project(store)
    make_subject(store)
    with raises_code(StateError, "project_not_active"):
        classify(store, "subj-1", "vol-1", "spiral")
    projects.set_project_status(store, actor=ACTOR, code="galaxies", status="active")
    classify(store, "subj-1", "vol-1", "spiral")
    with raises_code(ConflictError, "duplicate_classification", 1):
        classify(store, "subj-1", "vol-1", "elliptical")
    with raises_code(ValidationError, "unknown_option", 2):
        classify(store, "subj-1", "vol-2", "square")
    with raises_code(ValidationError, "invalid_classifier_id", 2):
        classify(store, "subj-1", "Vol One@example.org", "spiral")
    with raises_code(ValidationError, "out_of_range"):
        classify(store, "subj-1", "vol-2", "spiral", weight=0)
    with raises_code(ValidationError, "out_of_range"):
        classify(store, "subj-1", "vol-2", "spiral", weight=101)
    with raises_code(NotFoundError, "subject_not_found"):
        classify(store, "ghost", "vol-2", "spiral")
    projects.set_project_status(store, actor=ACTOR, code="galaxies", status="paused")
    with raises_code(StateError, "project_not_active"):
        classify(store, "subj-1", "vol-2", "spiral")
    rows, total = classifications.list_classifications(store, subject_code="subj-1")
    assert total == 1 and rows[0]["classifier_id"] == "vol-1"
    rows, total = classifications.list_classifications(store, classifier_id="vol-1")
    assert total == 1
    rows, total = classifications.list_classifications(
        store, project_code="galaxies", answer_option="spiral"
    )
    assert total == 1
    with raises_code(NotFoundError, "subject_not_found"):
        classifications.list_classifications(store, subject_code="ghost")


def test_expert_queue_and_verdict_segregation(store: Store) -> None:
    active_project(store)
    make_subject(store, "subj-a")
    make_subject(store, "subj-b")
    for classifier, answer in [("vol-1", "spiral"), ("vol-2", "spiral"), ("vol-3", "irregular")]:
        classify(store, "subj-a", classifier, answer)
    assert subjects.get_subject(store, "subj-a")["status"] == "retired-no-consensus"
    rows, total = subjects.expert_queue(store)
    assert total == 1 and rows[0]["code"] == "subj-a"
    rows, total = subjects.expert_queue(store, project_code="galaxies")
    assert total == 1
    with raises_code(NotFoundError, "project_not_found"):
        subjects.expert_queue(store, project_code="ghost")
    with raises_code(StateError, "subject_not_retired"):
        subjects.expert_verdict(store, actor="expert-1", code="subj-b", answer="spiral")
    with raises_code(ValidationError, "unknown_option"):
        subjects.expert_verdict(store, actor="expert-1", code="subj-a", answer="square")
    with raises_code(errors.PermissionDeniedError, "expert_not_segregated", 1):
        subjects.expert_verdict(store, actor="vol-1", code="subj-a", answer="spiral")
    resolved = subjects.expert_verdict(store, actor="expert-1", code="subj-a", answer="elliptical")
    assert resolved["status"] == "expert-resolved"
    assert resolved["expert_answer"] == "elliptical" and resolved["expert_actor"] == "expert-1"
    assert resolved["expert_resolved_at"]
    rows, total = subjects.expert_queue(store)
    assert total == 0 and rows == []
    actions = [
        row["action"]
        for row in store.query("SELECT action FROM audit_log WHERE entity = 'subject' ORDER BY id")
    ]
    assert "subject.expert_verdict" in actions


def test_unclassified_subject_consensus_detail(store: Store) -> None:
    active_project(store, retirement_count=4, consensus_threshold_bps=6000)
    make_subject(store, "subj-new")
    detail = subjects.subject_consensus(store, "subj-new")
    assert detail["status"] == "unclassified" and detail["classifications"] == 0
    assert detail["total_weight"] == 0 and detail["remaining_classifications"] == 4
    assert detail["consensus_answer"] is None and detail["consensus_bps"] == 0
    assert [row["votes"] for row in detail["options"]] == [0, 0, 0]  # type: ignore[union-attr]
    project = projects.get_project(store, "galaxies")
    assert project["subjects_by_status"]["unclassified"] == 1
    assert project["subject_count"] == 1


def test_weighted_tie_and_option_label_derivation(store: Store) -> None:
    make_project(store, "labels", options=["edge-on", "face_on", "merger=Merger pair"])
    options = projects.get_project(store, "labels")["options"]
    assert [row["label"] for row in options] == ["edge on", "face on", "Merger pair"]
    active_project(store, retirement_count=2, consensus_threshold_bps=4000)
    make_subject(store, "subj-tie")
    classify(store, "subj-tie", "vol-a", "spiral", weight=2)
    tied = classify(store, "subj-tie", "vol-b", "elliptical", weight=2)
    assert tied["subject_status"] == "retired-no-consensus"
    assert tied["consensus_bps"] == 5000 and tied["classification_count"] == 2
    detail = subjects.subject_consensus(store, "subj-tie")
    assert detail["total_weight"] == 4 and detail["remaining_classifications"] == 0
    weights = {row["option_code"]: row["weight"] for row in detail["options"]}  # type: ignore[union-attr]
    assert weights == {"spiral": 2, "elliptical": 2, "irregular": 0}


def test_expert_queue_paging_and_paused_subject_creation(store: Store) -> None:
    active_project(store, retirement_count=1, consensus_threshold_bps=10_000)
    for code in ("subj-q1", "subj-q2", "subj-q3"):
        make_subject(store, code)
        # One vote at a 10000 threshold with weight share 10000 would
        # consensus; split each subject across two classifiers instead.
    projects.set_project_status(store, actor=ACTOR, code="galaxies", status="paused")
    paused_subject = make_subject(store, "subj-paused")
    assert paused_subject["status"] == "unclassified"
    projects.set_project_status(store, actor=ACTOR, code="galaxies", status="active")
    for code in ("subj-q1", "subj-q2", "subj-q3"):
        classify(store, code, "vol-a", "spiral")
    rows, total = subjects.expert_queue(store, limit=2, offset=0)
    assert total == 0 and rows == []  # unanimous single votes reached consensus
    assert subjects.get_subject(store, "subj-q1")["status"] == "consensus"
