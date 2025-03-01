"""Bulk classification import from CSV or JSON-lines files.

Row semantics are the shared ingest contract (see
``ingest_common``), exactly like telemetry ingest: savepoint per
row, whole-file rollback by default, ``skip_invalid`` partial
commit, ``dry_run`` validation only, envelope errors exit 2, row
errors reported with their row numbers (exit 1).

CSV header is exactly ``subject,classifier,answer,weight`` (weight
may be blank for 1). JSON lines are objects with ``subject``,
``classifier``, ``answer``, and optional integer ``weight``. Every
row goes through the ordinary single-classification path, so
duplicate votes, closed subjects, paused projects, and consensus
recomputation behave identically to one-at-a-time recording. The
report counts subjects this file pushed to consensus or retirement.
"""

from __future__ import annotations

from astrovault import classifications
from astrovault.errors import refuse
from astrovault.ingest_common import check_row_fields, run_ingest
from astrovault.store import Store

CSV_HEADER = ("subject", "classifier", "answer", "weight")
_FIELDS = frozenset(CSV_HEADER)


def _row_kwargs(raw: object) -> dict[str, object]:
    """Validate one parsed row's shape into record_classification kwargs."""
    row = check_row_fields(raw, _FIELDS)
    subject = row.get("subject")
    classifier = row.get("classifier")
    answer = row.get("answer")
    if not all(isinstance(value, str) for value in (subject, classifier, answer)):
        raise refuse("ingest_row_shape", "subject, classifier, and answer must be text")
    weight = row.get("weight")
    if weight is None or weight == "":
        weight = 1
    elif isinstance(weight, str) and weight.isdigit():
        weight = int(weight)
    elif isinstance(weight, bool) or not isinstance(weight, int):
        raise refuse("ingest_row_shape", "weight must be an integer")
    return {
        "subject_code": subject,
        "classifier_id": classifier,
        "answer": answer,
        "weight": weight,
    }


def _apply(store: Store, actor: str, kwargs: dict[str, object]) -> dict[str, int]:
    result = classifications.record_classification(
        store,
        actor=actor,
        **kwargs,  # type: ignore[arg-type]
    )
    return {
        "consensus_reached": 1 if result["subject_status"] == "consensus" else 0,
        "retired_no_consensus": 1 if result["subject_status"] == "retired-no-consensus" else 0,
    }


def import_classifications(
    store: Store,
    *,
    actor: str,
    path: str,
    input_format: str | None = None,
    skip_invalid: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    """Import one file; returns the row report (CLI exits 1 on failures)."""
    return run_ingest(
        store,
        actor=actor,
        path=path,
        header=CSV_HEADER,
        row_kwargs=_row_kwargs,
        apply_row=_apply,
        audit_action="classification.import",
        audit_entity="classification_import",
        counter_names=("consensus_reached", "retired_no_consensus"),
        input_format=input_format,
        skip_invalid=skip_invalid,
        dry_run=dry_run,
    )
