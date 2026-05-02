"""Consensus computation for classification subjects.

A subject retires once it holds at least the project's
``retirement_count`` classifications. It reaches ``consensus`` only
when a unique top answer's weighted share — floored basis points, so
two of three is 6666 and never rounds up to a 6667 threshold — meets
``consensus_threshold_bps``; a tie for top weight is never consensus,
however low the threshold. Otherwise it retires as
``retired-no-consensus`` for expert review. Before retirement the
subject is ``unclassified`` (no votes) or ``in-progress``.

Recomputation is transactional with the classification that triggered
it and stores the derived status, count, consensus answer, and top
share on the subject row, so progress and metrics stay set-based.

Worked boundaries, all with floored basis points:

- Two spiral votes and one elliptical vote at retirement count three
  give spiral a 6666 bps share: consensus at a 6666 threshold, but
  retired-no-consensus at the common 6667 (two-thirds) threshold.
- One expert vote of weight three against one ordinary vote gives a
  7500 bps share, meeting a three-quarter threshold exactly.
- Two answers tied on weight never reach consensus, even when the
  tied share meets a low threshold, because there is no unique top
  answer for the subject to agree on.
- Unanimous early votes do not retire a subject early: retirement
  requires the full classification count, so a subject with two of
  three required votes stays in-progress however they agree.
"""

from __future__ import annotations

from astrovault.registry_write import update_row
from astrovault.store import Row, Store
from astrovault.validation_numbers import share_bps


def option_tallies(store: Store, subject: Row) -> list[Row]:
    """Per-option vote count, weight, and floored share for a subject.

    Every declared option appears, including zero-vote options, ordered
    by weight descending then option code so the top answer (and any
    tie) is deterministic.
    """
    rows = store.query(
        "SELECT o.option_code, o.label, COUNT(c.id) AS votes, "
        "COALESCE(SUM(c.weight), 0) AS weight "
        "FROM classification_options o "
        "LEFT JOIN classifications c ON c.project_code = o.project_code "
        "AND c.answer_option = o.option_code AND c.subject_code = ? "
        "WHERE o.project_code = ? "
        "GROUP BY o.option_code, o.label "
        "ORDER BY weight DESC, o.option_code",
        (subject["code"], subject["project_code"]),
    )
    total_weight = sum(int(row["weight"]) for row in rows)
    for row in rows:
        row["share_bps"] = share_bps(int(row["weight"]), total_weight)
    return rows


def recompute_subject(store: Store, subject: Row) -> Row:
    """Derive and store a subject's status from its classifications.

    Must run inside the caller's write transaction. Expert-resolved
    subjects are terminal and never recomputed back.
    """
    project = store.fetch("classification_projects", str(subject["project_code"]), "project")
    tallies = option_tallies(store, subject)
    votes = sum(int(row["votes"]) for row in tallies)
    top = tallies[0]
    tied = len(tallies) > 1 and int(tallies[1]["weight"]) == int(top["weight"]) and votes > 0
    share = int(top["share_bps"])
    if votes >= int(project["retirement_count"]):
        consensus = not tied and share >= int(project["consensus_threshold_bps"])
        status = "consensus" if consensus else "retired-no-consensus"
        answer: str | None = str(top["option_code"]) if consensus else None
    else:
        status = "in-progress" if votes else "unclassified"
        answer = None
    update_row(
        store,
        "classification_subjects",
        subject["code"],
        {
            "status": status,
            "classification_count": votes,
            "consensus_answer": answer,
            "consensus_bps": share,
        },
    )
    return store.fetch("classification_subjects", str(subject["code"]), "subject")
