"""Bulk classification import: row errors, rollback, skip, dry-run."""

from pathlib import Path

from astrovault import classification_import, subjects
from astrovault.errors import ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_classification import active_project, make_subject

CSV = """subject,classifier,answer,weight
subj-1,vol-1,spiral,
subj-1,vol-2,spiral,2
subj-1,vol-1,elliptical,1
subj-1,vol-3,square,1
ghost,vol-4,spiral,1
subj-1,vol-5,spiral
"""


def _write(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text)
    return str(path)


def _seed(store: Store) -> None:
    active_project(store)
    make_subject(store, "subj-1")


def test_csv_default_rolls_back_whole_file(store: Store, tmp_path: Path) -> None:
    _seed(store)
    report = classification_import.import_classifications(
        store, actor=ACTOR, path=_write(tmp_path, "c.csv", CSV)
    )
    assert report["total"] == 6 and report["applied"] == 0 and report["would_apply"] == 2
    assert report["failed"] == 4 and report["consensus_reached"] == 0
    codes = [(f["row"], f["error"]) for f in report["failures"]]  # type: ignore[union-attr]
    assert codes == [
        (3, "duplicate_classification"),
        (4, "unknown_option"),
        (5, "subject_not_found"),
        (6, "csv_row_arity"),
    ]
    assert subjects.get_subject(store, "subj-1")["classification_count"] == 0


def test_csv_skip_invalid_commits_and_reaches_consensus(store: Store, tmp_path: Path) -> None:
    _seed(store)
    text = CSV + "subj-1,vol-6,spiral,1\n"
    report = classification_import.import_classifications(
        store, actor=ACTOR, path=_write(tmp_path, "c.csv", text), skip_invalid=True
    )
    assert report["applied"] == 3 and report["failed"] == 4
    assert report["consensus_reached"] == 1 and report["retired_no_consensus"] == 0
    subject = subjects.get_subject(store, "subj-1")
    assert subject["status"] == "consensus" and subject["consensus_answer"] == "spiral"
    audit = store.query_one("SELECT action FROM audit_log WHERE action = 'classification.import'")
    assert audit is not None


def test_dry_run_and_retirement_counter(store: Store, tmp_path: Path) -> None:
    _seed(store)
    text = (
        "subject,classifier,answer,weight\n"
        "subj-1,vol-1,spiral,1\nsubj-1,vol-2,elliptical,1\nsubj-1,vol-3,irregular,1\n"
    )
    report = classification_import.import_classifications(
        store, actor=ACTOR, path=_write(tmp_path, "c.csv", text), dry_run=True
    )
    assert report["applied"] == 0 and report["would_apply"] == 3
    assert report["retired_no_consensus"] == 0
    assert subjects.get_subject(store, "subj-1")["status"] == "unclassified"
    report = classification_import.import_classifications(
        store, actor=ACTOR, path=_write(tmp_path, "c.csv", text)
    )
    assert report["applied"] == 3 and report["retired_no_consensus"] == 1
    assert subjects.get_subject(store, "subj-1")["status"] == "retired-no-consensus"


def test_jsonl_rows_and_errors(store: Store, tmp_path: Path) -> None:
    _seed(store)
    text = "\n".join(
        [
            '{"subject": "subj-1", "classifier": "vol-1", "answer": "spiral"}',
            "",
            '{"subject": "subj-1", "classifier": "vol-2", "answer": "spiral", "weight": 3}',
            "not json",
            '{"subject": "subj-1", "classifier": "vol-3", "answer": "spiral", "weight": 1.5}',
            '{"subject": "subj-1", "classifier": "vol-3", "answer": "spiral", "bogus": 1}',
            '["array"]',
            '{"subject": 7, "classifier": "vol-3", "answer": "spiral"}',
            '{"subject": "subj-1", "classifier": "vol-3", "answer": "spiral", "weight": true}',
            "",
        ]
    )
    report = classification_import.import_classifications(
        store, actor=ACTOR, path=_write(tmp_path, "c.jsonl", text), skip_invalid=True
    )
    assert report["total"] == 8 and report["applied"] == 2 and report["failed"] == 6
    codes = [f["error"] for f in report["failures"]]  # type: ignore[union-attr]
    assert codes == [
        "malformed_json_line",
        "ingest_row_shape",
        "ingest_row_unknown_field",
        "ingest_row_not_object",
        "ingest_row_shape",
        "ingest_row_shape",
    ]
    assert subjects.get_subject(store, "subj-1")["classification_count"] == 2


def test_import_envelope_errors(store: Store, tmp_path: Path) -> None:
    _seed(store)
    with raises_code(ValidationError, "csv_header_mismatch", 2):
        classification_import.import_classifications(
            store, actor=ACTOR, path=_write(tmp_path, "c.csv", "a,b,c\n1,2,3\n")
        )
    with raises_code(ValidationError, "invalid_format", 2):
        classification_import.import_classifications(
            store, actor=ACTOR, path=_write(tmp_path, "c.txt", "x")
        )
    report = classification_import.import_classifications(
        store,
        actor=ACTOR,
        path=_write(tmp_path, "c.txt", "subject,classifier,answer,weight\n"),
        input_format="csv",
    )
    assert report["total"] == 0 and report["applied"] == 0 and report["failed"] == 0
    assert report["consensus_reached"] == 0
