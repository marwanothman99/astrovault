"""Structured logging: levels, schema, correlation, file sink, redaction."""

import json
import stat
import sys
from pathlib import Path

import pytest

from astrovault.cli import main
from astrovault.store import Store
from astrovault.structured_log import (
    LogConfig,
    configure_logging,
    log_event,
    resolve_correlation_id,
    resolve_level,
)

_UNIX_PERMS = pytest.mark.skipif(sys.platform == "win32", reason="Unix file permissions")

SITE = [
    "site",
    "create",
    "cerro-alto",
    "--name",
    "Cerro Alto Secret Name",
    "--latitude",
    "-30.2",
    "--longitude",
    "-70.7",
    "--elevation-m",
    "2200",
]


def json_config() -> LogConfig:
    """The enabled JSON configuration the direct-logging tests share."""
    return LogConfig(
        json_format=True, correlation_id="corr-123456", command="site create", enabled=True
    )


def json_lines(err: str) -> list[dict[str, object]]:
    return [json.loads(line) for line in err.splitlines() if line.startswith("{")]


def test_json_schema_and_correlation_override(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "--db",
            str(blank_db),
            "--actor",
            "ops-lead",
            "--log-json",
            "--correlation-id",
            "req-12345678",
            *SITE,
        ]
    )
    assert code == 0
    records = json_lines(capsys.readouterr().err)
    assert [record["event"] for record in records] == [
        "command_start",
        "mutation",
        "command_finish",
    ]
    for record in records:
        assert record["correlation_id"] == "req-12345678"
        assert record["command"] == "site create"
        assert record["actor"] == "ops-lead"
        assert record["db"] == blank_db.name
        assert record["level"] == "info"
        assert "timestamp" in record
    mutation = records[1]
    assert mutation["action"] == "site.create"
    assert mutation["entity"] == "site"
    assert mutation["entity_id"] == "cerro-alto"
    # No payload, no path: the site name and db directory never ride along.
    err = json.dumps(records)
    assert "Secret Name" not in err
    assert str(blank_db.parent) not in err


def test_generated_correlation_id_is_uuid4_hex(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--db", str(blank_db), "--log-json", "health"]) == 0
    records = json_lines(capsys.readouterr().err)
    correlation = str(records[0]["correlation_id"])
    assert len(correlation) == 32
    assert all(char in "0123456789abcdef" for char in correlation)
    assert all(record["correlation_id"] == correlation for record in records)
    assert "actor" not in records[0]


def test_level_filtering_debug_and_warning(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = ["--db", str(blank_db), "--log-json"]
    assert main([*base, "--log-level", "debug", "health"]) == 0
    events = [record["event"] for record in json_lines(capsys.readouterr().err)]
    assert events == ["command_parsed", "command_start", "command_finish"]
    # Warning hides start/finish/mutation but keeps the error record.
    assert main([*base, "--log-level", "warning", "site", "show", "nowhere"]) == 1
    records = json_lines(capsys.readouterr().err)
    assert [record["event"] for record in records] == ["command_error"]
    assert records[0]["level"] == "error"
    assert records[0]["error_code"] == "site_not_found"
    assert records[0]["exit_code"] == 1
    # Error level alone on success is silent.
    assert main([*base, "--log-level", "error", "health"]) == 0
    assert json_lines(capsys.readouterr().err) == []


def test_level_from_env_enables_text_logging(
    blank_db: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ASTROVAULT_LOG_LEVEL", "INFO")
    assert resolve_level(None) == "info"
    assert main(["--db", str(blank_db), "health"]) == 0
    err = capsys.readouterr().err
    assert " info command_start correlation_id=" in err
    assert "command=health" in err
    assert not err.lstrip().startswith("{")


def test_invalid_level_and_correlation_are_typed_refusals(
    blank_db: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ASTROVAULT_LOG_LEVEL", "chatty")
    assert main(["--db", str(blank_db), "health"]) == 2
    assert "invalid_log_level" in capsys.readouterr().err
    monkeypatch.delenv("ASTROVAULT_LOG_LEVEL")
    assert main(["--db", str(blank_db), "--correlation-id", "x!", "health"]) == 2
    assert "invalid_correlation_id" in capsys.readouterr().err
    with pytest.raises(Exception, match="correlation id"):
        resolve_correlation_id("short")


@_UNIX_PERMS
def test_log_file_append_created_0600(
    blank_db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log_file = tmp_path / "logs" / "astrovault.log"
    args = ["--db", str(blank_db), "--log-json", "--log-file", str(log_file), "health"]
    assert main(args) == 0
    assert stat.S_IMODE(log_file.stat().st_mode) == 0o600
    first = log_file.read_text().splitlines()
    assert [json.loads(line)["event"] for line in first] == [
        "command_start",
        "command_finish",
    ]
    # stderr still receives the records; the file appends, not truncates.
    assert len(json_lines(capsys.readouterr().err)) == 2
    log_file.chmod(0o644)
    assert main(args) == 0
    capsys.readouterr()
    assert stat.S_IMODE(log_file.stat().st_mode) == 0o600
    assert len(log_file.read_text().splitlines()) == 4


def test_log_file_unusable_is_environment_error(
    blank_db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory")
    code = main(["--db", str(blank_db), "--log-file", str(blocker / "x.log"), "health"])
    assert code == 2
    assert "log_file_unusable" in capsys.readouterr().err


def test_unallowlisted_fields_are_dropped(capsys: pytest.CaptureFixture[str]) -> None:
    config = LogConfig(
        json_format=True,
        correlation_id="corr-123456",
        command="health",
        db_name="n.db",
        enabled=True,
    )
    with configure_logging(config):
        secret = "hunter" + "2"
        log_event("command_start", password=secret, payload={"a": 1})
    err = capsys.readouterr().err
    assert "hunter2" not in err
    assert "payload" not in err
    # Disabled and unconfigured logging are both silent no-ops.
    with configure_logging(LogConfig(enabled=False)):
        log_event("command_start")
    log_event("command_start")
    assert capsys.readouterr().err == ""


def test_rolled_back_mutation_is_not_logged(
    store: Store, capsys: pytest.CaptureFixture[str]
) -> None:
    config = json_config()
    with configure_logging(config):
        with pytest.raises(RuntimeError, match="boom"), store.transaction():
            store.audit("ops-lead", "site.create", "site", "ghost")
            raise RuntimeError("boom")
        # A savepoint rollback drops only its own buffered record.
        with store.transaction():
            store.audit("ops-lead", "site.create", "site", "kept")
            with pytest.raises(RuntimeError, match="boom"), store.savepoint():
                store.audit("ops-lead", "site.create", "site", "dropped")
                raise RuntimeError("boom")
    records = json_lines(capsys.readouterr().err)
    assert [record["entity_id"] for record in records] == ["kept"]


def test_audit_outside_transaction_logs_immediately(
    store: Store, capsys: pytest.CaptureFixture[str]
) -> None:
    config = json_config()
    with configure_logging(config):
        store.audit("ops-lead", "site.create", "site", "solo")
    records = json_lines(capsys.readouterr().err)
    assert [record["entity_id"] for record in records] == ["solo"]
