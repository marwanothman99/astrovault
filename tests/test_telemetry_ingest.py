"""Bulk telemetry ingest: row errors, rollback, skip-invalid, dry-run."""

from pathlib import Path

from astrovault import telemetry, telemetry_ingest
from astrovault.errors import ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_telemetry import make_channel

CSV = """channel,recorded_at,value,quality
dome-temp,2027-03-01T20:00:00Z,10,
dome-temp,2027-03-01T20:01:00Z,31,good
dome-temp,2027-03-01T20:02:00Z,999,good
ghost-1,2027-03-01T20:03:00Z,10,good
dome-temp,2027-03-01T20:04:00Z,10
"""


def _write(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text)
    return str(path)


def _count(store: Store) -> int:
    return int(store.query_one("SELECT COUNT(*) AS n FROM telemetry_readings")["n"])


def test_csv_default_rolls_back_whole_file(assets: Store, tmp_path: Path) -> None:
    make_channel(assets)
    report = telemetry_ingest.ingest_readings(
        assets, actor=ACTOR, path=_write(tmp_path, "r.csv", CSV)
    )
    assert report["total"] == 5 and report["applied"] == 0 and report["would_apply"] == 2
    assert report["failed"] == 3 and report["alerts_opened"] == 0
    codes = [(f["row"], f["error"]) for f in report["failures"]]  # type: ignore[union-attr]
    assert codes == [
        (3, "telemetry_value_out_of_range"),
        (4, "telemetry_channel_not_found"),
        (5, "csv_row_arity"),
    ]
    assert _count(assets) == 0
    assert assets.query_one("SELECT COUNT(*) AS n FROM alerts")["n"] == 0


def test_csv_skip_invalid_commits_valid_rows(assets: Store, tmp_path: Path) -> None:
    make_channel(assets)
    report = telemetry_ingest.ingest_readings(
        assets, actor=ACTOR, path=_write(tmp_path, "r.csv", CSV), skip_invalid=True
    )
    assert report["applied"] == 2 and report["failed"] == 3 and report["alerts_opened"] == 1
    assert _count(assets) == 2
    rows, total = telemetry.list_readings(assets, breach_level="crit")
    assert total == 1 and rows[0]["quality"] == "suspect"


def test_dry_run_applies_nothing(assets: Store, tmp_path: Path) -> None:
    make_channel(assets)
    clean = "channel,recorded_at,value,quality\ndome-temp,2027-03-01T20:00:00Z,10,\n"
    report = telemetry_ingest.ingest_readings(
        assets, actor=ACTOR, path=_write(tmp_path, "r.csv", clean), dry_run=True
    )
    assert report["applied"] == 0 and report["would_apply"] == 1 and report["failed"] == 0
    assert _count(assets) == 0
    report = telemetry_ingest.ingest_readings(
        assets, actor=ACTOR, path=_write(tmp_path, "r.csv", clean)
    )
    assert report["applied"] == 1 and _count(assets) == 1


def test_jsonl_rows_and_errors(assets: Store, tmp_path: Path) -> None:
    make_channel(assets)
    text = "\n".join(
        [
            '{"channel": "dome-temp", "recorded_at": "2027-03-01T20:00:00Z", "value": "10.5"}',
            "",
            '{"channel": "dome-temp", "recorded_at": "2027-03-01T20:01:00Z", "value_milli": 26000}',
            "not json",
            '{"channel": "dome-temp", "recorded_at": "2027-03-01T20:02:00Z", "value": 1.5}',
            '{"channel": "dome-temp", "recorded_at": "2027-03-01T20:03:00Z", "bogus": 1}',
            '["array"]',
            "",
        ]
    )
    report = telemetry_ingest.ingest_readings(
        assets, actor=ACTOR, path=_write(tmp_path, "r.jsonl", text), skip_invalid=True
    )
    assert report["total"] == 6 and report["applied"] == 2 and report["failed"] == 4
    codes = [f["error"] for f in report["failures"]]  # type: ignore[union-attr]
    assert codes == [
        "malformed_json_line",
        "ingest_row_shape",
        "ingest_row_unknown_field",
        "ingest_row_not_object",
    ]
    rows, _ = telemetry.list_readings(assets, channel_code="dome-temp")
    assert [row["value"] for row in rows] == ["26", "10.5"]


def test_ingest_envelope_errors(assets: Store, tmp_path: Path) -> None:
    make_channel(assets)
    with raises_code(ValidationError, "csv_header_mismatch", 2):
        telemetry_ingest.ingest_readings(
            assets, actor=ACTOR, path=_write(tmp_path, "r.csv", "a,b,c\n1,2,3\n")
        )
    with raises_code(ValidationError, "csv_empty", 2):
        telemetry_ingest.ingest_readings(assets, actor=ACTOR, path=_write(tmp_path, "e.csv", ""))
    with raises_code(ValidationError, "invalid_format", 2):
        telemetry_ingest.ingest_readings(assets, actor=ACTOR, path=_write(tmp_path, "r.txt", "x"))
    with raises_code(Exception, "ingest_unreadable", 2):
        telemetry_ingest.ingest_readings(assets, actor=ACTOR, path=str(tmp_path / "nope.csv"))
    # Explicit format overrides the extension.
    report = telemetry_ingest.ingest_readings(
        assets,
        actor=ACTOR,
        path=_write(tmp_path, "r.txt", "channel,recorded_at,value,quality\n"),
        input_format="csv",
    )
    assert report["total"] == 0 and report["applied"] == 0 and report["failed"] == 0
