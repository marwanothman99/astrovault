"""Classification subjects: the items volunteers classify.

A subject belongs to one project, may reference the product it was
cut from, and carries an image reference (a path or URL recorded as
text; Astrovault never fetches it). Gold-standard subjects carry a known
answer from the project's vocabulary, used to measure classifier
accuracy; ordinary subjects must not carry one. Subject status is
derived by :mod:`astrovault.consensus` on every classification and is
never set directly.

Subjects retired without consensus form the expert review queue. An
expert verdict sets the final answer and moves the subject to
``expert-resolved``; the deciding actor must not be one of the
subject's classifiers (segregation), and the actor is recorded on
the subject and in the audit trail.

Gold-standard subjects follow the same lifecycle as ordinary ones:
they collect votes, retire, and can reach consensus or the expert
queue. Their known answer is used only by the accuracy reports; it
never short-circuits voting, because a gold subject that volunteers
recognised as a test would measure nothing. Operators should mix
gold subjects into a project at a rate volunteers cannot predict,
and should not name them recognisably in image references.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.classification_projects import project_options
from astrovault.consensus import option_tallies
from astrovault.declarations_funding_releases import SUBJECT_STATUSES
from astrovault.errors import denied, refuse, state
from astrovault.registry_shapes import inserter, lister
from astrovault.store import Row, Store
from astrovault.validation_text import (
    optional_code,
    optional_text,
    require_actor_code,
    require_actor_codes,
    require_code,
    require_text,
)

_insert = inserter("classification_subjects", "subject")


def require_option(store: Store, project_code: str, answer: str | None, field: str) -> str:
    """Validate an answer against the project's declared vocabulary."""
    answer_code = require_code(answer, field)
    options = [str(row["option_code"]) for row in project_options(store, project_code)]
    if answer_code not in options:
        raise refuse(
            "unknown_option",
            f"{field} {answer_code!r} is not an option of project {project_code} "
            f"({', '.join(options)})",
        )
    return answer_code


def create_subject(
    store: Store,
    *,
    actor: str,
    code: str,
    project_code: str,
    image_reference: str,
    product_code: str | None = None,
    is_gold: bool = False,
    gold_answer: str | None = None,
    notes: str = "",
) -> Row:
    actor, code, project_code = require_actor_codes(actor, code=code, project_code=project_code)
    product_code = optional_code(product_code, "product_code")
    if not isinstance(is_gold, bool):
        raise refuse("invalid_boolean", "is_gold must be true or false")
    if is_gold and not gold_answer:
        raise refuse("gold_answer_required", "a gold-standard subject needs --gold-answer")
    if not is_gold and gold_answer:
        raise refuse(
            "gold_answer_not_allowed",
            "only a gold-standard subject may carry a known answer",
        )
    values = rc.coded_values(
        code,
        status="unclassified",
        project_code=project_code,
        product_code=product_code,
        image_reference=require_text(image_reference, "image_reference", max_length=1000),
        is_gold=1 if is_gold else 0,
        gold_answer=None,
        created_by=actor,
        notes=optional_text(notes, "notes"),
    )
    with store.transaction():
        project = store.fetch("classification_projects", project_code, "project")
        if project["status"] == "completed":
            raise state(
                "project_completed",
                f"project {project_code} is completed; it takes no new subjects",
            )
        if product_code is not None:
            store.fetch("data_products", product_code, "product")
        if is_gold:
            values["gold_answer"] = require_option(store, project_code, gold_answer, "gold_answer")
        return _insert(
            store, values, actor, project=project_code, gold=is_gold, product=product_code
        )


def get_subject(store: Store, code: str) -> Row:
    return store.fetch("classification_subjects", require_code(code), "subject")


list_subjects = lister(
    "classification_subjects",
    SUBJECT_STATUSES,
    ("code", "image_reference", "notes"),
    filters=(("project_code", None), ("product_code", None), ("is_gold", "flag")),
    parent=("project_code", "classification_projects", "project"),
)


def subject_consensus(store: Store, code: str) -> dict[str, object]:
    """One subject with per-option tallies and retirement progress."""
    subject = get_subject(store, code)
    project = store.fetch("classification_projects", str(subject["project_code"]), "project")
    tallies = option_tallies(store, subject)
    votes = sum(int(row["votes"]) for row in tallies)
    return {
        "subject": subject,
        "project_code": subject["project_code"],
        "status": subject["status"],
        "classifications": votes,
        "total_weight": sum(int(row["weight"]) for row in tallies),
        "retirement_count": project["retirement_count"],
        "remaining_classifications": max(int(project["retirement_count"]) - votes, 0),
        "consensus_threshold_bps": project["consensus_threshold_bps"],
        "consensus_answer": subject["consensus_answer"],
        "consensus_bps": subject["consensus_bps"],
        "options": tallies,
    }


def expert_queue(
    store: Store,
    *,
    project_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Subjects retired without consensus, oldest first, paged."""
    project_code = optional_code(project_code, "project_code")
    if project_code is not None:
        store.fetch("classification_projects", project_code, "project")
    return rc.paged_table(
        store,
        "classification_subjects",
        equals={"status": "retired-no-consensus", "project_code": project_code},
        order_by="created_at, code",
        page=(limit, offset),
    )


def expert_verdict(store: Store, *, actor: str, code: str, answer: str) -> Row:
    """Resolve a retired-no-consensus subject with an expert answer.

    Segregated: the actor must not be among the subject's classifiers,
    so nobody who voted on a subject also settles it.
    """
    actor, code = require_actor_code(actor, code)
    with store.transaction():
        subject = store.fetch("classification_subjects", code, "subject")
        if subject["status"] != "retired-no-consensus":
            raise state(
                "subject_not_retired",
                f"subject {code} is {subject['status']}; only retired-no-consensus "
                "subjects take an expert verdict",
            )
        answer_code = require_option(store, str(subject["project_code"]), answer, "answer")
        classifiers = {
            str(row["classifier_id"])
            for row in store.query(
                "SELECT classifier_id FROM classifications WHERE subject_code = ?",
                (code,),
            )
        }
        if actor in classifiers:
            raise denied(
                "expert_not_segregated",
                f"actor {actor} classified subject {code}; an expert verdict "
                "must come from someone who did not vote on it",
            )
        return rc.apply_update(
            store,
            actor,
            code,
            {
                "status": "expert-resolved",
                "expert_answer": answer_code,
                "expert_actor": actor,
                "expert_resolved_at": rc.now_text(),
            },
            "subject.expert_verdict",
            {"answer": answer_code, "classifiers": sorted(classifiers)},
            table="classification_subjects",
            label="subject",
        )
