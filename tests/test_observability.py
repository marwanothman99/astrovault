import json
from pathlib import Path

import pytest

from astrovault.cli import main
from astrovault.metrics import metrics
from astrovault.store import Store
from astrovault.structured_log import logging_enabled
from tests.test_proposals import open_cycle, seed_cycle, seed_people, seed_proposal


def test_metrics_counts_by_status(store: Store) -> None:
    seed_people(store)
    seed_cycle(store)
    seed_proposal(store)
    open_cycle(store)
    result = metrics(store)
    by_status = result["by_status"]
    assert isinstance(by_status, dict)
    assert by_status["cycle"] == {"open": 1}
    assert by_status["proposal"] == {"draft": 1}
    assert by_status["investigator"] == {"active": 4}
    assert by_status["site"] == {}
    totals = result["totals"]
    assert isinstance(totals, dict)
    assert totals["proposal"] == 1
    assert result["reviews"] == 0
    assert isinstance(result["audit_entries"], int) and result["audit_entries"] > 0


def test_metrics_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    assert main(["--db", str(db), "--json", "metrics"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["totals"]["site"] == 0
    assert payload["by_status"]["proposal"] == {}


def test_structured_logging_flag(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    assert main(["--db", str(db), "--log-json", "health"]) == 0
    captured = capsys.readouterr()
    lines = [json.loads(line) for line in captured.err.splitlines()]
    assert [line["event"] for line in lines] == ["command_start", "command_finish"]
    assert lines[0]["command"] == "health"
    assert lines[1]["exit_code"] == 0
    assert lines[1]["duration_ms"] >= 0
    # Nothing sensitive rides along: no actor, no database path.
    assert "ops" not in captured.err
    assert str(db) not in captured.err


def test_structured_logging_env_and_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "n.db"
    monkeypatch.setenv("ASTROVAULT_LOG_JSON", "1")
    assert logging_enabled(False) is True
    assert main(["--db", str(db), "site", "show", "nowhere"]) == 1
    captured = capsys.readouterr()
    events = [json.loads(line) for line in captured.err.splitlines() if line.startswith("{")]
    assert events[-1]["event"] == "command_finish"
    assert events[-1]["command"] == "site show"
    assert events[-1]["exit_code"] == 1
    monkeypatch.delenv("ASTROVAULT_LOG_JSON")
    assert logging_enabled(False) is False
    assert logging_enabled(True) is True
    assert main(["--db", str(db), "health"]) == 0
    assert capsys.readouterr().err == ""
