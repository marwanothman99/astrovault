"""Prometheus exposition: format, escaping, ordering, atomic output."""

import json
import re
import stat
import sys
from pathlib import Path

import pytest

from astrovault.cli import main
from astrovault.error_events import record_error_event
from astrovault.metrics_prometheus import escape_label_value, render_prometheus
from astrovault.store import Store
from tests.test_proposals import open_cycle, seed_proposal

_UNIX_PERMS = pytest.mark.skipif(sys.platform == "win32", reason="Unix file permissions")

SAMPLE_RE = re.compile(r"^([a-z_][a-z0-9_]*)(\{[^}]*\})? (-?\d+)$")


def test_exposition_shape_and_values(store: Store, cycle_store: Store, people_store: Store) -> None:
    seed_proposal(store)
    open_cycle(store)
    record_error_event(
        store,
        correlation_id="corr-123456",
        command="site show",
        error_code="site_not_found",
        exit_code=1,
        message="site not found: nowhere",
        actor=None,
    )
    text = render_prometheus(store)
    lines = text.splitlines()
    assert text.endswith("\n")
    families = [line.split()[2] for line in lines if line.startswith("# HELP ")]
    assert families == sorted(families)
    types = {line.split()[2]: line.split()[3] for line in lines if line.startswith("# TYPE ")}
    assert set(types) == set(families)
    assert types["astrovault_entity_records"] == "gauge"
    assert types["astrovault_audit_actions_total"] == "counter"
    assert types["astrovault_error_events_total"] == "counter"
    for line in lines:
        if not line.startswith("#"):
            assert SAMPLE_RE.match(line), line
    assert 'astrovault_entity_records{entity="proposal",status="draft"} 1' in lines
    assert 'astrovault_entity_records{entity="cycle",status="open"} 1' in lines
    assert 'astrovault_entity_total{entity="proposal"} 1' in lines
    assert 'astrovault_entity_total{entity="site"} 0' in lines
    assert 'astrovault_error_events_total{error_code="site_not_found"} 1' in lines
    assert "astrovault_error_events_last_24h 1" in lines
    assert "astrovault_schema_version 30" in lines
    assert "astrovault_up 1" in lines
    assert any(
        line.startswith('astrovault_audit_actions_total{action="proposal.create"}') for line in lines
    )
    # Summary gauges ride along; no histogram is invented.
    assert any(line.startswith("astrovault_pipeline_queued_jobs ") for line in lines)
    assert "histogram" not in text
    # Deterministic: rendering twice gives identical bytes.
    assert render_prometheus(store) == text


def test_label_escaping() -> None:
    assert escape_label_value('a"b') == 'a\\"b'
    assert escape_label_value("a\\b") == "a\\\\b"
    assert escape_label_value("a\nb") == "a\\nb"
    assert escape_label_value("plain") == "plain"


def test_metrics_cli_formats(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    base = ["--db", str(blank_db)]
    # Original behaviour preserved: report text, JSON under --json.
    assert main([*base, "metrics"]) == 0
    assert "by_status" in capsys.readouterr().out
    assert main([*base, "--json", "metrics"]) == 0
    assert json.loads(capsys.readouterr().out)["totals"]["site"] == 0
    # --format json emits JSON without the global flag.
    assert main([*base, "metrics", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["totals"]["site"] == 0
    assert main([*base, "metrics", "--format", "prometheus"]) == 0
    out = capsys.readouterr().out
    assert "# TYPE astrovault_entity_records gauge" in out
    assert 'astrovault_entity_total{entity="site"} 0' in out


@_UNIX_PERMS
def test_metrics_output_file_atomic(
    blank_db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "collect" / "astrovault.prom"
    code = main(
        [
            "--db",
            str(blank_db),
            "--json",
            "metrics",
            "--format",
            "prometheus",
            "--output",
            str(target),
        ]
    )
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["format"] == "prometheus"
    assert summary["output"] == "astrovault.prom"
    assert summary["bytes"] == target.stat().st_size
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert "astrovault_up 1" in target.read_text()
    # No temporary left behind, and a second write replaces cleanly.
    assert [path.name for path in target.parent.iterdir()] == ["astrovault.prom"]
    assert (
        main(
            [
                "--db",
                str(blank_db),
                "metrics",
                "--format",
                "json",
                "--output",
                str(target),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert json.loads(target.read_text())["totals"]["site"] == 0
    # Default format with --output writes the report text.
    assert main(["--db", str(blank_db), "metrics", "--output", str(target)]) == 0
    capsys.readouterr()
    assert "by_status" in target.read_text()
    # --json with --output and no --format writes JSON.
    assert main(["--db", str(blank_db), "--json", "metrics", "--output", str(target)]) == 0
    capsys.readouterr()
    assert json.loads(target.read_text())["totals"]["site"] == 0


def test_metrics_output_unusable(blank_db: Path, tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory")
    code = main(
        [
            "--db",
            str(blank_db),
            "metrics",
            "--format",
            "prometheus",
            "--output",
            str(blocker / "x.prom"),
        ]
    )
    assert code == 2
    assert "metrics_output_unusable" in capsys.readouterr().err
    assert [path.name for path in tmp_path.iterdir() if ".tmp-" in path.name] == []
