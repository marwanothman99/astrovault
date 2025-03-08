"""Citizen-science classification projects and their answer vocabulary.

A project asks one question about subjects cut from a release or other
product source (``source_description`` records that provenance in
words; ``release_code`` links the release when there is one). The
answer vocabulary is declared at creation as option rows — at least
two, each ``code`` or ``code=Label`` — and may grow only while the
project is draft, so the meaning of existing classifications never
shifts under them. ``retirement_count`` is how many classifications a
subject needs before it retires; ``consensus_threshold_bps`` is the
weighted top-answer share (floored basis points) consensus requires.

Completing a project is refused while subjects are still open
(unclassified or in-progress): finish or retire them first, so a
completed project's progress report is final.

Choosing the retirement count and threshold is a trade-off between
volunteer effort and label quality. A count of three with a 6667
threshold retires most clear subjects on three agreeing votes while
sending every split decision to experts; a count of five with a
6000 threshold tolerates one dissenting vote in five. Because the
share is floored, thresholds that are exact fractions (5000, 7500,
10000) behave intuitively, while two-thirds must be written 6666 to
admit two-of-three or 6667 to require unanimity at count three.
"""

from __future__ import annotations

from collections.abc import Sequence

from astrovault import registry_common as rc
from astrovault.declarations_funding_releases import (
    CLASSIFICATION_PROJECT_STATUSES,
    CLASSIFICATION_PROJECT_TRANSITIONS,
    SUBJECT_OPEN_STATUSES,
    SUBJECT_STATUSES,
)
from astrovault.errors import conflict, refuse, state
from astrovault.registry_shapes import inserter, lister, status_setter
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_int
from astrovault.validation_text import (
    optional_code,
    optional_text,
    require_actor_code,
    require_code,
    require_text,
)

MAX_OPTIONS = 50
_insert = inserter("classification_projects", "classification_project")


def _parse_options(options: Sequence[str] | None) -> list[tuple[str, str]]:
    """Validate ``code`` / ``code=Label`` option declarations."""
    if not options:
        raise refuse(
            "options_required",
            "a classification project needs at least two --option answers",
        )
    parsed: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw in options:
        if not isinstance(raw, str):
            raise refuse("invalid_option", "each option must be text: code or code=Label")
        code_text, separator, label_text = raw.partition("=")
        code = require_code(code_text.strip(), "option_code")
        label = (
            require_text(label_text, "option_label", max_length=200)
            if separator
            else code.replace("-", " ").replace("_", " ")
        )
        if code in seen:
            raise refuse("duplicate_option", f"option {code} is declared twice")
        seen.add(code)
        parsed.append((code, label))
    if len(parsed) < 2:
        raise refuse(
            "options_required",
            "a classification project needs at least two --option answers",
        )
    if len(parsed) > MAX_OPTIONS:
        raise refuse("too_many_options", f"at most {MAX_OPTIONS} options per project")
    return parsed


def _insert_option(store: Store, project_code: str, code: str, label: str, order: int) -> Row:
    row_id = rc.insert_row(
        store,
        "classification_options",
        {
            "project_code": project_code,
            "option_code": code,
            "label": label,
            "sort_order": order,
        },
    )
    return rc.fetch_by_id(store, "classification_options", row_id, "classification_option")


def project_options(store: Store, project_code: str) -> list[Row]:
    """A project's declared answers in declaration order."""
    return store.query(
        "SELECT * FROM classification_options WHERE project_code = ? "
        "ORDER BY sort_order, option_code",
        (project_code,),
    )


def _enrich(store: Store, project: Row) -> Row:
    project["options"] = project_options(store, str(project["code"]))
    counts = {
        str(row["status"]): int(row["n"])
        for row in store.query(
            "SELECT status, COUNT(*) AS n FROM classification_subjects "
            "WHERE project_code = ? GROUP BY status",
            (project["code"],),
        )
    }
    project["subjects_by_status"] = {status: counts.get(status, 0) for status in SUBJECT_STATUSES}
    project["subject_count"] = sum(counts.values())
    return project


def create_project(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    source_description: str,
    question: str,
    options: Sequence[str] | None = None,
    release_code: str | None = None,
    retirement_count: int = 5,
    consensus_threshold_bps: int = 6667,
    notes: str = "",
) -> Row:
    actor, code = require_actor_code(actor, code)
    parsed = _parse_options(options)
    release_code = optional_code(release_code, "release_code")
    values = rc.coded_values(
        code,
        status="draft",
        name=require_text(name, "name"),
        release_code=release_code,
        source_description=require_text(source_description, "source_description"),
        question=require_text(question, "question"),
        retirement_count=require_int(retirement_count, "retirement_count", minimum=1, maximum=1000),
        consensus_threshold_bps=require_int(
            consensus_threshold_bps, "consensus_threshold_bps", minimum=1, maximum=10_000
        ),
        notes=optional_text(notes, "notes"),
    )
    with store.transaction():
        if release_code is not None:
            store.fetch("data_releases", release_code, "release")
        row = _insert(
            store,
            values,
            actor,
            options=[option for option, _label in parsed],
            release=release_code,
        )
        for order, (option_code, label) in enumerate(parsed):
            _insert_option(store, code, option_code, label, order)
        return _enrich(store, row)


def get_project(store: Store, code: str) -> Row:
    return _enrich(store, store.fetch("classification_projects", require_code(code), "project"))


def _guard_project_complete(store: Store, project: Row, status: str) -> None:
    if status != "completed":
        return
    placeholders = ", ".join("?" for _ in SUBJECT_OPEN_STATUSES)
    row = store.query_one(
        f"SELECT COUNT(*) AS n FROM classification_subjects "  # noqa: S608
        f"WHERE project_code = ? AND status IN ({placeholders})",
        (project["code"], *SUBJECT_OPEN_STATUSES),
    )
    open_subjects = int(row["n"]) if row else 0
    if open_subjects:
        raise state(
            "project_has_open_subjects",
            f"project {project['code']} still has {open_subjects} open subject(s); "
            "retire them before completing it",
        )


list_projects = lister(
    "classification_projects",
    CLASSIFICATION_PROJECT_STATUSES,
    ("code", "name", "question", "source_description", "notes"),
    filters=(("release_code", None),),
    parent=("release_code", "data_releases", "release"),
)
set_project_status = status_setter(
    "classification_projects",
    "classification_project",
    CLASSIFICATION_PROJECT_STATUSES,
    CLASSIFICATION_PROJECT_TRANSITIONS,
    guard=_guard_project_complete,
)


def add_project_option(store: Store, *, actor: str, code: str, option: str, label: str = "") -> Row:
    """Add one answer option while the project is still draft."""
    actor, code = require_actor_code(actor, code)
    option_code = require_code(option, "option_code")
    label_text = (
        require_text(label, "option_label", max_length=200)
        if label
        else option_code.replace("-", " ").replace("_", " ")
    )
    with store.transaction():
        project = store.fetch("classification_projects", code, "project")
        if project["status"] != "draft":
            raise state(
                "project_not_draft",
                f"project {code} is {project['status']}; options may only be "
                "added while it is draft",
            )
        existing = project_options(store, code)
        if any(row["option_code"] == option_code for row in existing):
            raise conflict("option_exists", f"project {code} already declares option {option_code}")
        if len(existing) >= MAX_OPTIONS:
            raise refuse("too_many_options", f"at most {MAX_OPTIONS} options per project")
        row = _insert_option(store, code, option_code, label_text, len(existing))
        store.audit_action(actor, "classification_project.add_option", code, option=option_code)
        return row
