"""CLI end-to-end: config, job, and notify groups."""

from pathlib import Path

import pytest

from astrovault.cli import main
from tests.conftest import json_cmd, run_cmd, run_json


@pytest.fixture()
def network_db(db: Path) -> Path:
    """The shared CLI network seed (run-1 on cam-1, prop-1 accepted)."""
    return db


def test_config_cli_lifecycle(network_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, created = json_cmd(
        network_db,
        capsys,
        "config create cfg-1 --instrument cam-1 --name deep --kind imaging "
        "--filter V --binning-x 2 --binning-y 2 --gain 1.25 "
        "--default-exposure-seconds 600",
    )
    assert code == 0 and created["version"] == 1 and created["gain"] == "1.25"
    assert run_cmd(network_db, "config activate cfg-1") == 0
    active = run_json(network_db, capsys, "config active --instrument cam-1 --kind imaging")
    assert active["code"] == "cfg-1"
    code, check = json_cmd(network_db, capsys, "config check cfg-1 --run run-1")
    assert code == 0 and check["compatible"] is True
    code, cloned = json_cmd(
        network_db, capsys, "config new-version cfg-1 --new-code cfg-2 --binning-x 4"
    )
    assert code == 0 and cloned["version"] == 2 and cloned["binning"] == "4x2"
    code, check = json_cmd(network_db, capsys, "config check cfg-2 --run run-1")
    assert code == 1 and check["reasons"] == ["config_not_active"]
    assert run_cmd(network_db, "config activate cfg-2") == 0
    retired = run_json(network_db, capsys, "config show cfg-1")
    assert retired["status"] == "retired"
    listing = run_json(network_db, capsys, "config list --instrument cam-1")
    assert listing["total"] == 2
    # Exposure inherits config defaults through the CLI too.
    code, exposure = json_cmd(
        network_db,
        capsys,
        "exposure create --run run-1 --target m31 --instrument cam-1 "
        "--started-at 2027-03-01T20:05:00Z --config cfg-2",
    )
    assert code == 0 and exposure["duration_seconds"] == 600
    assert exposure["config_code"] == "cfg-2"


def test_job_cli_lifecycle_and_dependencies(
    network_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run_cmd(
            network_db,
            "job create job-a --pipeline reduce --pipeline-version 2.0 --run run-1 "
            "--queued-at 2027-03-02T00:00:00Z",
        )
        == 0
    )
    assert (
        run_cmd(
            network_db,
            "job create job-b --pipeline stack --pipeline-version 1.0 --run run-1 "
            "--depends-on job-a --queued-at 2027-03-02T00:00:00Z",
        )
        == 0
    )
    # Blocked claim is a typed conflict (exit 1).
    assert run_cmd(network_db, "job claim job-b", actor="worker-1") == 1
    code, claimed = json_cmd(
        network_db,
        capsys,
        "job claim-next --at 2027-03-02T00:05:00Z",
        actor="worker-1",
    )
    assert code == 0 and claimed["claimed"]["code"] == "job-a"
    code, empty = json_cmd(network_db, capsys, "job claim-next", actor="worker-2")
    assert code == 1 and empty["claimed"] is None
    assert (
        run_cmd(
            network_db,
            "job heartbeat job-a --at 2027-03-02T00:10:00Z",
            actor="worker-1",
        )
        == 0
    )
    code, stale = json_cmd(
        network_db,
        capsys,
        "job stale --as-of 2027-03-02T01:00:00Z --older-than-minutes 30",
    )
    assert code == 1 and stale["stale_count"] == 1
    assert (
        run_cmd(
            network_db,
            "job succeed job-a --at 2027-03-02T00:30:00Z",
            actor="worker-1",
        )
        == 0
    )
    deps = run_json(network_db, capsys, "job dependencies job-b")
    assert deps["claimable"] is True
    graph = run_json(network_db, capsys, "job graph")
    assert graph["roots"] == ["job-a"] and graph["blocked"] == []
    assert run_cmd(network_db, "job claim job-b --at 2027-03-02T00:35:00Z", actor="worker-2") == 0
    assert (
        run_cmd(
            network_db,
            "job fail job-b --reason boom --at 2027-03-02T00:40:00Z",
            actor="worker-2",
        )
        == 0
    )
    code, retried = json_cmd(network_db, capsys, "job retry job-b --at 2027-03-02T01:00:00Z")
    assert code == 0 and retried["attempt_count"] == 2
    listing = run_json(network_db, capsys, "job list --status queued")
    assert listing["total"] == 1


def test_notify_cli_outbox(
    network_db: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # The network seed decided a proposal and awarded an allocation:
    # both events are already in the outbox.
    listing = run_json(network_db, capsys, "notify list --status pending")
    kinds = {row["kind"] for row in listing["records"]}
    assert {"proposal-decided", "allocation-awarded"} <= kinds
    code, dry = json_cmd(network_db, capsys, "notify dispatch --dry-run")
    assert code == 0 and dry["dry_run"] is True and dry["count"] >= 2
    assert "pat@example.org" in dry["rendered"]
    handoff = tmp_path / "mail.txt"
    code, sent = json_cmd(
        network_db,
        capsys,
        f"notify dispatch --mark-sent --output {handoff}",
    )
    assert code == 0 and sent["count"] >= 2
    assert "Subject: Proposal prop-1 accepted" in handoff.read_text()
    listing = run_json(network_db, capsys, "notify list --status pending")
    assert listing["total"] == 0
    # Manual enqueue with template values, dedupe, suppression.
    enqueue = (
        "notify enqueue --kind run-reminder --to pat@example.org "
        "--dedupe-key run-reminder:run-1:manual --value run_code=run-1 "
        "--value telescope_code=tel-1 --value starts_at=2027-03-01T20:00:00Z "
        "--value ends_at=2027-03-01T23:00:00Z"
    )
    code, row = json_cmd(network_db, capsys, enqueue)
    assert code == 0 and row["duplicate"] is False
    code, again = json_cmd(network_db, capsys, enqueue)
    assert code == 0 and again["duplicate"] is True
    assert run_cmd(network_db, "notify suppress pat@example.org --reason bounced") == 0
    suppressed = run_json(network_db, capsys, "notify suppressed")
    assert suppressed["total"] == 1
    templates = run_json(network_db, capsys, "notify templates")
    assert {t["kind"] for t in templates["templates"]} >= {"run-reminder"}
    code, scan = json_cmd(
        network_db,
        capsys,
        "notify scan-run-reminders --as-of 2027-03-01T00:00:00Z --within-hours 24",
    )
    assert code == 0 and scan["enqueued"] == ["run-1"]
    # The reminder to the suppressed address lands suppressed.
    listing = run_json(network_db, capsys, "notify list --status suppressed")
    assert listing["total"] == 1


def test_notify_enqueue_bad_value_flag(network_db: Path) -> None:
    assert (
        main(
            [
                "--db",
                str(network_db),
                "--actor",
                "ops",
                "notify",
                "enqueue",
                "--kind",
                "run-reminder",
                "--to",
                "pat@example.org",
                "--dedupe-key",
                "x",
                "--value",
                "no-equals-sign",
            ]
        )
        == 2
    )


def test_metrics_and_health_pipeline_counts(
    network_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run_cmd(
            network_db,
            "config create cfg-1 --instrument cam-1 --name deep --kind imaging",
        )
        == 0
    )
    assert run_cmd(network_db, "config activate cfg-1") == 0
    assert (
        run_cmd(
            network_db,
            "job create job-a --pipeline reduce --pipeline-version 2.0 --run run-1",
        )
        == 0
    )
    assert (
        run_cmd(
            network_db,
            "job create job-b --pipeline stack --pipeline-version 1.0 --run run-1 "
            "--depends-on job-a",
        )
        == 0
    )
    metrics = run_json(network_db, capsys, "metrics")
    assert metrics["by_status"]["pipeline_job"] == {"queued": 2}
    assert metrics["by_status"]["instrument_config"] == {"active": 1}
    assert metrics["pipeline"]["queued_jobs"] == 2
    assert metrics["pipeline"]["blocked_jobs"] == 1
    assert metrics["pipeline"]["pending_notifications"] >= 2
    assert metrics["pipeline"]["active_configs"] == 1
    health = run_json(network_db, capsys, "health")
    assert health["status"] == "ok"
    assert health["counts"]["pipeline_jobs"] == 2
    assert health["counts"]["job_dependencies"] == 1
    assert health["pipeline"] == metrics["pipeline"]
