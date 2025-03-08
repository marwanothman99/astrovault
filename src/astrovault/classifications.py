"""Classifications: one volunteer's answer to one subject.

The classifier is a public volunteer identifier (validated as a
stable handle, never an email address); the actor recording the
classification is separate and audited. A classifier votes at most
once per subject — a duplicate is a typed conflict, with the unique
constraint as the backstop. ``weight`` is the recorded integer vote
weight (expert volunteers may carry more); it is set by the operator
at record time and never adjusted automatically from gold-standard
accuracy (see ``classification_reports`` for the suggestion report).

Only an active project's open subjects (unclassified or in-progress)
accept classifications. Each recorded vote recomputes the subject's
derived status in the same transaction.

The recorded row is returned enriched with the subject's new status,
consensus answer, consensus share, and classification count, so a
caller recording votes one at a time can see retirement and
consensus happen without a second query. Bulk import uses the same
enrichment to count how many subjects a file pushed to consensus or
to retirement without consensus. A vote that would close a subject
is still recorded normally; only votes after closure are refused.
Closure is therefore never a surprise mid-import: the row that
retires a subject succeeds, and later rows for it fail cleanly.
"""

from __future__ import annotations

import sqlite3

from astrovault import registry_common as rc
from astrovault.consensus import recompute_subject
from astrovault.declarations_funding_releases import SUBJECT_OPEN_STATUSES
from astrovault.errors import conflict, state
from astrovault.registry_shapes import child_lister
from astrovault.store import Row, Store
from astrovault.subjects import require_option
from astrovault.validation_numbers import require_int
from astrovault.validation_text import (
    require_actor_codes,
    require_classifier_id,
)

MAX_WEIGHT = 100


def record_classification(
    store: Store,
    *,
    actor: str,
    subject_code: str,
    classifier_id: str,
    answer: str,
    weight: int = 1,
) -> Row:
    actor, subject_code = require_actor_codes(actor, subject_code=subject_code)
    classifier_id = require_classifier_id(classifier_id)
    weight = require_int(weight, "weight", minimum=1, maximum=MAX_WEIGHT)
    with store.transaction():
        subject = store.fetch("classification_subjects", subject_code, "subject")
        project = store.fetch("classification_projects", str(subject["project_code"]), "project")
        if project["status"] != "active":
            raise state(
                "project_not_active",
                f"project {project['code']} is {project['status']}; classifications "
                "are accepted only while it is active",
            )
        if subject["status"] not in SUBJECT_OPEN_STATUSES:
            raise state(
                "subject_closed",
                f"subject {subject_code} is {subject['status']} and takes "
                "no further classifications",
            )
        answer_code = require_option(store, str(subject["project_code"]), answer, "answer")
        # The (subject, classifier) unique constraint is the arbiter,
        # including under a concurrent writer; map its violation.
        try:
            row_id = rc.insert_row(
                store,
                "classifications",
                {
                    "subject_code": subject_code,
                    "project_code": subject["project_code"],
                    "classifier_id": classifier_id,
                    "answer_option": answer_code,
                    "weight": weight,
                    "recorded_by": actor,
                },
            )
        except sqlite3.IntegrityError as exc:
            raise conflict(
                "duplicate_classification",
                f"classifier {classifier_id} has already classified subject {subject_code}",
            ) from exc
        updated = recompute_subject(store, subject)
        store.audit_action(
            actor,
            "classification.create",
            subject_code,
            classifier=classifier_id,
            answer=answer_code,
            weight=weight,
            subject_status=updated["status"],
        )
        row = rc.fetch_by_id(store, "classifications", row_id, "classification")
        row["subject_status"] = updated["status"]
        row["consensus_answer"] = updated["consensus_answer"]
        row["consensus_bps"] = updated["consensus_bps"]
        row["classification_count"] = updated["classification_count"]
        return row


list_classifications = child_lister(
    "classifications",
    "id",
    (
        ("subject_code", None),
        ("project_code", None),
        ("classifier_id", "text64"),
        ("answer_option", None),
    ),
    parent=("subject_code", "classification_subjects", "subject"),
)
