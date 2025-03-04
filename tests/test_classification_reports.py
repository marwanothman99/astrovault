"""Project progress, classifier stats, leaderboard, weight suggestions."""

import pytest

from astrovault import classification_reports as reports
from astrovault.errors import NotFoundError, ValidationError
from astrovault.store import Store
from tests.conftest import raises_code
from tests.test_classification import active_project, classify, make_subject


def seed_votes(store: Store) -> None:
    """galaxies: one consensus, one retired, one in-progress, one gold."""
    active_project(store)  # retirement 3, threshold 6667
    make_subject(store, "subj-cons")
    make_subject(store, "subj-ret")
    make_subject(store, "subj-open")
    make_subject(store, "gold-1", is_gold=True, gold_answer="spiral")
    for classifier in ("vol-1", "vol-2", "vol-3"):
        classify(store, "subj-cons", classifier, "spiral")
    classify(store, "subj-ret", "vol-1", "spiral")
    classify(store, "subj-ret", "vol-2", "elliptical")
    classify(store, "subj-ret", "vol-3", "irregular")
    classify(store, "subj-open", "vol-1", "elliptical")
    classify(store, "gold-1", "vol-1", "spiral")
    classify(store, "gold-1", "vol-2", "elliptical")


def test_project_progress_counts_and_bps(store: Store) -> None:
    seed_votes(store)
    progress = reports.project_progress(store, "galaxies")
    assert progress["subjects"] == 4 and progress["gold_subjects"] == 1
    assert progress["subjects_by_status"] == {
        "unclassified": 0,
        "in-progress": 2,
        "consensus": 1,
        "retired-no-consensus": 1,
        "expert-resolved": 0,
    }
    assert progress["terminal_subjects"] == 2 and progress["completion_bps"] == 5000
    assert progress["consensus_subjects"] == 1 and progress["consensus_bps"] == 2500
    assert progress["classifications"] == 9
    # subj-open needs 2 more, gold-1 needs 1 more.
    assert progress["pending_classifications"] == 3
    options = {row["option_code"]: row for row in progress["options"]}  # type: ignore[union-attr]
    assert options["spiral"]["votes"] == 5 and options["spiral"]["share_bps"] == 5555
    assert options["elliptical"]["votes"] == 3 and options["irregular"]["votes"] == 1
    with raises_code(NotFoundError, "project_not_found"):
        reports.project_progress(store, "ghost")


def test_classifier_stats_agreement_and_gold(store: Store) -> None:
    seed_votes(store)
    vol1 = reports.classifier_stats(store, classifier_id="vol-1")
    assert vol1["classifications"] == 4 and vol1["total_weight"] == 4
    assert vol1["gold_total"] == 1 and vol1["gold_correct"] == 1
    assert vol1["gold_accuracy_bps"] == 10_000 and vol1["suggested_weight"] == 1
    assert vol1["consensus_total"] == 1 and vol1["consensus_agree"] == 1
    assert vol1["agreement_bps"] == 10_000
    vol2 = reports.classifier_stats(store, classifier_id="vol-2", project_code="galaxies")
    assert vol2["gold_accuracy_bps"] == 0 and vol2["agreement_bps"] == 10_000
    ghost = reports.classifier_stats(store, classifier_id="ghost-1")
    assert ghost["classifications"] == 0 and ghost["gold_accuracy_bps"] is None
    assert ghost["agreement_bps"] is None and ghost["suggested_weight"] == 1
    with raises_code(ValidationError, "invalid_classifier_id", 2):
        reports.classifier_stats(store, classifier_id="Bad Id")
    with raises_code(NotFoundError, "project_not_found"):
        reports.classifier_stats(store, classifier_id="vol-1", project_code="ghost")


@pytest.mark.parametrize(
    ("gold_total", "gold_correct", "expected"),
    [
        (0, 0, 1),
        (4, 4, 1),  # perfect but too few gold answers
        (5, 4, 2),  # 8000 bps over five
        (5, 3, 1),  # 6000 bps
        (10, 9, 3),  # 9000 bps over ten
        (10, 8, 2),  # 8000 bps over ten
        (20, 19, 3),
    ],
)
def test_suggested_weight_rule(gold_total: int, gold_correct: int, expected: int) -> None:
    assert reports.suggested_weight(gold_total, gold_correct) == expected


def test_gold_accuracy_drives_suggestion_report(store: Store) -> None:
    active_project(store, retirement_count=2, consensus_threshold_bps=10_000)
    for index in range(10):
        make_subject(store, f"gold-{index}", is_gold=True, gold_answer="spiral")
        classify(store, f"gold-{index}", "sharp-1", "spiral" if index < 9 else "elliptical")
        classify(store, f"gold-{index}", "weak-1", "elliptical")
    sharp = reports.classifier_stats(store, classifier_id="sharp-1")
    assert sharp["gold_accuracy_bps"] == 9000 and sharp["suggested_weight"] == 3
    weak = reports.classifier_stats(store, classifier_id="weak-1")
    assert weak["gold_accuracy_bps"] == 0 and weak["suggested_weight"] == 1
    rows, total = reports.weight_suggestions(store)
    assert total == 2 and rows[0]["classifier_id"] == "sharp-1"
    assert rows[0]["suggested_weight"] == 3 and rows[1]["classifier_id"] == "weak-1"


def test_leaderboard_order_paging_and_filter(store: Store) -> None:
    seed_votes(store)
    active_project(store, "other", retirement_count=1)
    make_subject(store, "subj-other", project_code="other")
    classify(store, "subj-other", "vol-9", "spiral")
    rows, total = reports.leaderboard(store)
    assert total == 4
    assert [row["classifier_id"] for row in rows] == ["vol-1", "vol-2", "vol-3", "vol-9"]
    assert rows[0]["classifications"] == 4 and rows[0]["agreement_bps"] == 10_000
    page, total = reports.leaderboard(store, limit=2, offset=2)
    assert total == 4 and [row["classifier_id"] for row in page] == ["vol-3", "vol-9"]
    rows, total = reports.leaderboard(store, project_code="other")
    assert total == 1 and rows[0]["classifier_id"] == "vol-9"
    rows, total = reports.weight_suggestions(store, project_code="galaxies")
    assert total == 3 and rows[0]["classifier_id"] == "vol-1"  # only gold-correct
    with raises_code(NotFoundError, "project_not_found"):
        reports.leaderboard(store, project_code="ghost")
    with raises_code(ValidationError, "out_of_range"):
        reports.leaderboard(store, limit=0)


def test_empty_progress_and_expert_agreement(store: Store) -> None:
    from astrovault import subjects

    active_project(store, "empty-proj")
    progress = reports.project_progress(store, "empty-proj")
    assert progress["subjects"] == 0 and progress["completion_bps"] == 0
    assert progress["pending_classifications"] == 0
    assert all(row["share_bps"] == 0 for row in progress["options"])  # type: ignore[union-attr]
    seed_votes(store)
    subjects.expert_verdict(store, actor="expert-1", code="subj-ret", answer="spiral")
    vol1 = reports.classifier_stats(store, classifier_id="vol-1")
    assert vol1["expert_total"] == 1 and vol1["expert_agree"] == 1
    vol2 = reports.classifier_stats(store, classifier_id="vol-2")
    assert vol2["expert_total"] == 1 and vol2["expert_agree"] == 0
    progress = reports.project_progress(store, "galaxies")
    assert progress["subjects_by_status"]["expert-resolved"] == 1  # type: ignore[index]
    assert progress["terminal_subjects"] == 2 and progress["completion_bps"] == 5000


def test_progress_weighted_option_shares(store: Store) -> None:
    active_project(store, retirement_count=2, consensus_threshold_bps=7500)
    make_subject(store, "subj-weighted")
    classify(store, "subj-weighted", "expert-1", "spiral", weight=3)
    classify(store, "subj-weighted", "vol-1", "elliptical", weight=1)
    progress = reports.project_progress(store, "galaxies")
    shares = {row["option_code"]: row["share_bps"] for row in progress["options"]}  # type: ignore[union-attr]
    assert shares == {"spiral": 7500, "elliptical": 2500, "irregular": 0}
    assert progress["consensus_subjects"] == 1 and progress["completion_bps"] == 10_000
    assert progress["pending_classifications"] == 0
    stats = reports.classifier_stats(store, classifier_id="expert-1")
    assert stats["total_weight"] == 3 and stats["agreement_bps"] == 10_000
