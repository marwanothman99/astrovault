"""Classification reports: project progress and classifier quality.

Agreement is measured only on consensus subjects (the volunteer's
answer equals the stored consensus answer); gold accuracy only on
gold-standard subjects (answer equals the known answer). Both are
floored basis points, ``None`` when there is nothing to measure yet
rather than a misleading zero.

The weight suggestion is a report, never an automatic change: a
classifier with at least ten gold answers at 9000+ bps accuracy is
suggested weight 3, at least five at 7500+ bps weight 2, everyone
else weight 1. An operator applies a suggestion by recording future
classifications with that weight; past votes keep theirs.

The sample-size floors matter as much as the accuracy floors: four
correct gold answers out of four is 10000 bps but still suggests
weight 1, because four subjects cannot distinguish a careful
classifier from a lucky one. Nine of ten (9000 bps) suggests weight
3, eight of ten (8000 bps) weight 2, and four of five (8000 bps)
also weight 2. Agreement with consensus is reported for context but
never feeds the suggestion, since consensus can itself be wrong and
gold subjects are the only ground truth available.
"""

from __future__ import annotations

from functools import partial

from astrovault import registry_common as rc
from astrovault.declarations_funding_releases import (
    SUBJECT_STATUSES,
    SUBJECT_TERMINAL_STATUSES,
)
from astrovault.store import Row, Store
from astrovault.validation_numbers import share_bps
from astrovault.validation_text import (
    optional_code,
    require_classifier_id,
    require_code,
)


def _bps_or_none(part: int, total: int) -> int | None:
    return share_bps(part, total) if total else None


def suggested_weight(gold_total: int, gold_correct: int) -> int:
    """The documented suggestion rule; see the module docstring."""
    accuracy = _bps_or_none(gold_correct, gold_total) or 0
    if gold_total >= 10 and accuracy >= 9000:
        return 3
    if gold_total >= 5 and accuracy >= 7500:
        return 2
    return 1


def _enrich_classifier(row: Row) -> Row:
    row["gold_accuracy_bps"] = _bps_or_none(int(row["gold_correct"]), int(row["gold_total"]))
    row["agreement_bps"] = _bps_or_none(int(row["consensus_agree"]), int(row["consensus_total"]))
    row["suggested_weight"] = suggested_weight(int(row["gold_total"]), int(row["gold_correct"]))
    return row


# Aggregate columns shared by the single-classifier and leaderboard
# queries: totals split by gold/consensus/expert subject outcomes.
_CLASSIFIER_AGGREGATES = (
    "COUNT(*) AS classifications, "
    "COALESCE(SUM(c.weight), 0) AS total_weight, "
    "COALESCE(SUM(s.is_gold), 0) AS gold_total, "
    "COALESCE(SUM(s.is_gold = 1 AND c.answer_option = s.gold_answer), 0) AS gold_correct, "
    "COALESCE(SUM(s.status = 'consensus'), 0) AS consensus_total, "
    "COALESCE(SUM(s.status = 'consensus' AND c.answer_option = s.consensus_answer), 0) "
    "AS consensus_agree, "
    "COALESCE(SUM(s.status = 'expert-resolved'), 0) AS expert_total, "
    "COALESCE(SUM(s.status = 'expert-resolved' AND c.answer_option = s.expert_answer), 0) "
    "AS expert_agree"
)
_CLASSIFIER_FROM = (
    "FROM classifications c JOIN classification_subjects s ON s.code = c.subject_code"
)


def classifier_stats(
    store: Store, *, classifier_id: str, project_code: str | None = None
) -> dict[str, object]:
    """One classifier's counts, agreement, gold accuracy, suggestion."""
    classifier_id = require_classifier_id(classifier_id)
    project_code = optional_code(project_code, "project_code")
    if project_code is not None:
        store.fetch("classification_projects", project_code, "project")
    row = store.query_one(
        f"SELECT {_CLASSIFIER_AGGREGATES} {_CLASSIFIER_FROM} "
        "WHERE c.classifier_id = :classifier "
        "AND (:project IS NULL OR c.project_code = :project)",
        {"classifier": classifier_id, "project": project_code},
    )
    stats = _enrich_classifier(dict(row) if row else {})
    return {"classifier_id": classifier_id, "project_code": project_code, **stats}


def _grouped_classifiers(
    store: Store,
    *,
    order_by: str,
    project_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    project_code = optional_code(project_code, "project_code")
    if project_code is not None:
        store.fetch("classification_projects", project_code, "project")
    limit, offset = rc.page_bounds(limit, offset)
    counted = store.query_one(
        "SELECT COUNT(DISTINCT classifier_id) AS n FROM classifications "
        "WHERE (:project IS NULL OR project_code = :project)",
        {"project": project_code},
    )
    rows = store.query(
        f"SELECT c.classifier_id, {_CLASSIFIER_AGGREGATES} {_CLASSIFIER_FROM} "
        "WHERE (:project IS NULL OR c.project_code = :project) "
        f"GROUP BY c.classifier_id ORDER BY {order_by} LIMIT :limit OFFSET :offset",
        {"project": project_code, "limit": limit, "offset": offset},
    )
    return [_enrich_classifier(row) for row in rows], int(counted["n"]) if counted else 0


# Ranked classifier pages: one grouped query, two orderings.
leaderboard = partial(_grouped_classifiers, order_by="classifications DESC, c.classifier_id")
weight_suggestions = partial(
    _grouped_classifiers,
    order_by=(
        "CASE WHEN gold_total = 0 THEN -1 "
        "ELSE gold_correct * 10000 / gold_total END DESC, "
        "gold_total DESC, c.classifier_id"
    ),
)


def project_progress(store: Store, code: str) -> dict[str, object]:
    """Subject/classification progress for one project, exact bps."""
    project = store.fetch("classification_projects", require_code(code), "project")
    counts = {
        str(row["status"]): int(row["n"])
        for row in store.query(
            "SELECT status, COUNT(*) AS n FROM classification_subjects "
            "WHERE project_code = ? GROUP BY status",
            (code,),
        )
    }
    totals = store.query_one(
        "SELECT COUNT(*) AS subjects, COALESCE(SUM(is_gold), 0) AS gold_subjects, "
        "COALESCE(SUM(classification_count), 0) AS classifications, "
        "COALESCE(SUM(CASE WHEN status IN ('unclassified', 'in-progress') "
        "THEN MAX(? - classification_count, 0) ELSE 0 END), 0) AS pending_classifications "
        "FROM classification_subjects WHERE project_code = ?",
        (project["retirement_count"], code),
    )
    subjects = int(totals["subjects"]) if totals else 0
    terminal = sum(counts.get(status, 0) for status in SUBJECT_TERMINAL_STATUSES)
    options = store.query(
        "SELECT o.option_code, o.label, COUNT(c.id) AS votes, "
        "COALESCE(SUM(c.weight), 0) AS weight "
        "FROM classification_options o "
        "LEFT JOIN classifications c ON c.project_code = o.project_code "
        "AND c.answer_option = o.option_code "
        "WHERE o.project_code = ? GROUP BY o.option_code, o.label "
        "ORDER BY o.sort_order, o.option_code",
        (code,),
    )
    total_weight = sum(int(row["weight"]) for row in options)
    for row in options:
        row["share_bps"] = share_bps(int(row["weight"]), total_weight)
    return {
        "code": code,
        "status": project["status"],
        "subjects": subjects,
        "gold_subjects": int(totals["gold_subjects"]) if totals else 0,
        "subjects_by_status": {status: counts.get(status, 0) for status in SUBJECT_STATUSES},
        "terminal_subjects": terminal,
        "completion_bps": share_bps(terminal, subjects),
        "consensus_subjects": counts.get("consensus", 0),
        "consensus_bps": share_bps(counts.get("consensus", 0), subjects),
        "classifications": int(totals["classifications"]) if totals else 0,
        "pending_classifications": int(totals["pending_classifications"]) if totals else 0,
        "retirement_count": project["retirement_count"],
        "consensus_threshold_bps": project["consensus_threshold_bps"],
        "options": options,
    }
