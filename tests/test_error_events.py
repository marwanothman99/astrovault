"""Local error tracking: recording, listing, summary, prune, health."""

import json
from pathlib import Path

import pytest

from astrovault import cli as cli_module
from astrovault.cli import main
from astrovault.error_events import (
    error_event_summary,
    list_error_events,
    prune_error_events,
    record_error_event,
    show_error_event,
    truncate_message,
)
from astrovault.errors import NotFoundError, ValidationError
from astrovault.health import health
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from tests.conftest import raises_code


def record(store: Store, code: str = "site_not_found", exit_code: int = 1, **kw: object) -> int:
    defaults: dict[str, object] = {
        "correlation_id": "corr-123456",
        "command": "site show",
        "error_code": code,
        "exit_code": exit_code,
        "message": "site not found: nowhere",
        "actor": None,
    }
    defaults.update(kw)
    return record_error_event(store, **defaults)  # type: ignore[arg-type]


def test_migration_20_and_record_list_show(store: Store) -> None:
    assert LATEST_VERSION == 27
    assert store.schema_version() == 27
    first = record(store)
    record(store, code="validation_error", exit_code=2, actor="ops-lead")
    rows, total = list_error_events(store)
    assert total == 2
    assert [row["error_code"] for row in rows] == ["validation_error", "site_not_found"]
    assert rows[0]["actor"] == "ops-lead"
    shown = show_error_event(store, id=first)
    assert shown["correlation_id"] == "corr-123456"
    assert shown["command"] == "site show"
    filtered, filtered_total = list_error_events(store, error_code="site_not_found")
    assert filtered_total == 1 and len(filtered) == 1
    page, _ = list_error_events(store, limit=1, offset=1)
    assert [row["id"] for row in page] == [first]
    with raises_code(NotFoundError, "error_event_not_found", 1):
        show_error_event(store, id=9999)
    with raises_code(ValidationError, "out_of_range", 2):
        list_error_events(store, limit=0)


def test_message_truncation(store: Store) -> None:
    assert truncate_message("short") == "short"
    long_id = record(store, message="x" * 900)
    stored = show_error_event(store, id=long_id)["message"]
    assert len(stored) == 500 and stored.endswith("…")


def test_summary_grouping_and_prune(store: Store) -> None:
    record(store)
    record(store)
    record(store, code="internal_error", exit_code=2)
    store.conn.execute(
        "UPDATE error_events SET occurred_at = '2020-01-01T00:00:00Z' "
        "WHERE error_code = 'internal_error'"
    )
    summary = error_event_summary(store)
    assert summary["total"] == 3
    assert summary["last_24h"] == 2
    by_code = summary["by_code"]
    assert isinstance(by_code, list)
    assert [(row["error_code"], row["events"]) for row in by_code] == [
        ("site_not_found", 2),
        ("internal_error", 1),
    ]
    assert summary["by_exit_code"] == [
        {"exit_code": 1, "events": 2},
        {"exit_code": 2, "events": 1},
    ]
    result = prune_error_events(store, actor="ops-lead", older_than_days=30)
    assert result["deleted"] == 1
    assert result["older_than_days"] == 30
    assert list_error_events(store)[1] == 2
    audit = store.query_one(
        "SELECT action, entity, entity_id FROM audit_log WHERE entity = 'error_event'"
    )
    assert audit == {
        "action": "error_event.prune",
        "entity": "error_event",
        "entity_id": "older-than-30d",
    }
    # Zero days prunes everything recorded before now.
    store.conn.execute(
        "UPDATE error_events SET occurred_at = '2020-01-01T00:00:00Z' "
        "WHERE error_code = 'site_not_found'"
    )
    assert prune_error_events(store, actor="ops-lead", older_than_days=0)["deleted"] == 2
    with raises_code(ValidationError, "out_of_range", 2):
        prune_error_events(store, actor="ops-lead", older_than_days=-1)
    empty = error_event_summary(store)
    assert empty["total"] == 0 and empty["first_occurred_at"] is None


def test_cli_records_typed_errors(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["--db", str(blank_db), "--correlation-id", "req-abcdef12"]
    assert main([*args, "site", "show", "nowhere"]) == 1
    capsys.readouterr()
    assert main(["--db", str(blank_db), "--json", "errors", "list"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total"] == 1
    row = payload["records"][0]
    assert row["error_code"] == "site_not_found"
    assert row["correlation_id"] == "req-abcdef12"
    assert row["command"] == "site show"
    assert row["exit_code"] == 1
    assert main(["--db", str(blank_db), "--json", "errors", "show", str(row["id"])]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == row["id"]
    assert main(["--db", str(blank_db), "--json", "errors", "summary"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["total"] == 1 and summary["last_24h"] == 1
    # Prune is a mutation: actor required, then it deletes and reports.
    assert main(["--db", str(blank_db), "errors", "prune", "--older-than-days", "0"]) == 2
    capsys.readouterr()
    with Store(blank_db) as store:
        store.conn.execute(
            "UPDATE error_events SET occurred_at = '2020-01-01T00:00:00Z' "
            "WHERE error_code = 'site_not_found'"
        )
    prune_argv = ["--db", str(blank_db), "--actor", "ops-lead", "--json"]
    code = main([*prune_argv, "errors", "prune", "--older-than-days", "30"])
    assert code == 0
    # The actor_required failure above was recorded too, and is recent.
    assert json.loads(capsys.readouterr().out)["deleted"] == 1


def test_cli_unexpected_exception_recorded_without_traceback(
    blank_db: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(store: Store, args: object) -> tuple[object, str]:
        raise RuntimeError("kaboom-detail")

    monkeypatch.setattr(cli_module, "_health", explode)
    # The cached parser captured the original handler; rebuild it.
    monkeypatch.setattr(cli_module, "_PARSER", None)
    assert main(["--db", str(blank_db), "health"]) == 2
    err = capsys.readouterr().err
    assert "error [internal_error]" in err
    assert "correlation_id=" in err
    assert "Traceback" not in err
    with Store(blank_db) as store:
        rows, total = list_error_events(store)
    assert total == 1
    assert rows[0]["error_code"] == "internal_error"
    assert "RuntimeError: kaboom-detail" in rows[0]["message"]
    # --debug adds the traceback for the operator who asked.
    assert main(["--db", str(blank_db), "--debug", "health"]) == 2
    assert "Traceback" in capsys.readouterr().err
    monkeypatch.setattr(cli_module, "_PARSER", None)


def test_recording_failure_never_masks_original_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A directory where the database file should be: the command fails
    # with database_unusable and the ledger write fails too, noted on
    # stderr after the original error, exit code unchanged.
    db_dir = tmp_path / "db-as-directory"
    db_dir.mkdir()
    assert main(["--db", str(db_dir), "health"]) == 2
    err = capsys.readouterr().err
    assert "error [database_unusable]" in err
    assert "note: could not record error event [database_unusable]" in err


def test_health_observability_block(store: Store) -> None:
    record(store)
    report = health(store)
    observability = report["observability"]
    assert isinstance(observability, dict)
    assert observability["error_events_last_24h"] == 1
    assert observability["error_events_total"] == 1
    assert observability["pending_notifications"] == 0
    assert observability["queued_jobs"] == 0
    assert observability["open_alerts"] == 0
    logging_summary = observability["logging"]
    assert isinstance(logging_summary, dict)
    assert logging_summary["enabled"] is False
    counts = report["counts"]
    assert isinstance(counts, dict) and counts["error_events"] == 1
    assert report["status"] == "ok"  # recorded errors do not degrade DB health


def test_health_logging_summary_via_cli(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        [
            "--db",
            str(blank_db),
            "--log-json",
            "--correlation-id",
            "req-health42",
            "--json",
            "health",
        ]
    )
    assert code == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    logging_summary = payload["observability"]["logging"]
    assert logging_summary == {
        "enabled": True,
        "level": "info",
        "format": "json",
        "correlation_id": "req-health42",
        "log_file": None,
    }


def test_show_missing_error_event(store: Store) -> None:
    with raises_code(NotFoundError, "error_event_not_found"):
        show_error_event(store, id=9999)
