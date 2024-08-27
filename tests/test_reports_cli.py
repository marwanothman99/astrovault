import json
from pathlib import Path

import pytest

from astrovault.cli import main
from tests.conftest import run_cmd, run_json

REPORT_COMMANDS = (
    "report utilisation --from 2027-03-01 --to 2027-03-31",
    "report proposals --cycle cycle-2027a",
    "report archive --as-of 2027-03-31",
    "report billing --as-of 2027-03-31",
    "report safety --as-of 2027-03-31T00:00:00Z",
    "report observers",
    "report catalogue",
)


def test_reports_json_and_text(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for command in REPORT_COMMANDS:
        payload = run_json(db, capsys, command)
        assert payload["report"] == command.split()[1]
        assert "totals" in payload and "filters" in payload
        assert run_cmd(db, command) == 0
        text = capsys.readouterr().out
        assert f"report: {command.split()[1]}" in text
        assert "totals:" in text
    utilisation = run_json(db, capsys, "report utilisation")
    assert utilisation["totals"]["allocated_minutes"] == 600
    assert utilisation["totals"]["total_runs"] == 1
    catalogue = run_json(db, capsys, "report catalogue")
    names = [row["report"] for row in catalogue["reports"]["records"]]
    assert names == [
        "utilisation",
        "proposals",
        "archive",
        "billing",
        "safety",
        "observers",
        "catalogue",
    ]


def test_report_errors_and_empty_database(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("utilisation", "proposals", "archive", "billing", "safety", "observers"):
        payload = run_json(blank_db, capsys, f"report {name}")
        assert payload["report"] == name
    assert run_json(blank_db, capsys, "report utilisation")["totals"]["total_runs"] == 0
    assert run_cmd(blank_db, "report utilisation --site nowhere") == 1
    assert "site_not_found" in capsys.readouterr().err
    assert run_cmd(blank_db, "report proposals --from 2027-04-01 --to 2027-03-01") == 2
    assert "invalid_date_range" in capsys.readouterr().err
    assert (
        main(["--db", str(blank_db), "--json", "report", "billing", "--institution", "nope"]) == 1
    )
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "institution_not_found"
