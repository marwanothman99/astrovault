"""CLI end-to-end: funding, grant, expenditure, agreement, milestone."""

from pathlib import Path

import pytest

from tests.conftest import json_cmd, run_cmd, run_strict, seed_network_cli


def seed_grant_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_network_cli(db, capsys)
    commands = (
        "funding create nsf-like --name Foundation --kind foundation "
        "--contact-email grants@example.org",
        "grant create grant-1 --source nsf-like --title Survey --pi pi-1 "
        "--institution astro-inst --total 12000.00 --starts-on 2027-01-01 "
        "--ends-on 2027-12-31 --overhead-bps 1000 --reporting-cadence-months 6",
        "grant budget-add grant-1 --category personnel --allocated 6000.00",
        "grant budget-add grant-1 --category equipment --allocated-cents 300000",
        "grant budget-add grant-1 --category overhead --allocated 1200.00",
        "grant status grant-1 active",
    )
    for command in commands:
        assert run_cmd(db, command, capsys=capsys) == 0, command


def seed_agreement_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create = (
        "agreement create agree-1 --institution astro-inst --kind mou "
        "--starts-on 2027-01-01 --ends-on 2027-12-31 "
        "--guaranteed-minutes-per-cycle 600"
    )
    assert run_cmd(db, create, capsys=capsys) == 0
    assert run_cmd(db, "agreement status agree-1 active", capsys=capsys) == 0


def test_grant_cli_end_to_end(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_grant_cli(blank_db, capsys)
    code, grant = json_cmd(blank_db, capsys, "grant show grant-1")
    assert code == 0 and grant["allocated_cents"] == 1_020_000
    assert grant["unallocated_cents"] == 180_000 and grant["overhead_ok"] is True
    code, budget = json_cmd(blank_db, capsys, "grant budget grant-1")
    assert code == 0 and budget["total"] == 3
    # Over-allocation is a typed conflict (exit 1), not a crash.
    code = run_cmd(blank_db, "grant budget-add grant-1 --category travel --allocated 1800.01")
    assert code == 1
    assert "budget_over_allocated" in capsys.readouterr().err
    code, _payload = json_cmd(blank_db, capsys, "funding list --kind foundation")
    assert code == 0
    code, expenditure = json_cmd(
        blank_db,
        capsys,
        "expenditure create exp-1 --grant grant-1 --category personnel "
        "--amount 3000.00 --spent-on 2027-06-15 --payee Payroll "
        "--description Salary",
        actor="recorder",
    )
    assert code == 0 and expenditure["status"] == "recorded"
    # Segregation: the recorder cannot approve their own expenditure.
    code = run_cmd(blank_db, "expenditure approve exp-1", actor="recorder")
    assert code == 1
    assert "expenditure_segregation" in capsys.readouterr().err
    code, approved = json_cmd(blank_db, capsys, "expenditure approve exp-1", actor="finance")
    assert code == 0 and approved["status"] == "approved"
    code, reimbursed = json_cmd(blank_db, capsys, "expenditure reimburse exp-1", actor="finance")
    assert code == 0 and reimbursed["status"] == "reimbursed"
    code, listed = json_cmd(blank_db, capsys, "expenditure list --grant grant-1")
    assert code == 0 and listed["total"] == 1
    # Burn rate at risk exits 1 with the full payload (hand-computed
    # in tests/test_grants.py: exhaustion 2027-12-29).
    code, report = json_cmd(blank_db, capsys, "grant burn-rate grant-1 --as-of 2027-07-01")
    assert code == 1 and report["at_risk"] is True
    personnel = next(line for line in report["categories"] if line["category"] == "personnel")
    assert personnel["projected_exhaustion_on"] == "2027-12-29"


def test_agreement_and_milestone_cli(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_grant_cli(blank_db, capsys)
    commands = (
        "agreement create agree-1 --institution astro-inst --kind facility-access "
        "--starts-on 2027-01-01 --ends-on 2027-12-31 "
        "--guaranteed-minutes-per-cycle 900 --credit-terms rollover",
        "agreement status agree-1 active",
        "agreement inkind-create ink-1 --agreement agree-1 "
        "--description Detector-loan --valued 2500.00 --contributed-on 2027-03-01",
        "milestone create ms-1 --grant grant-1 --title Release --due-on 2027-06-30",
    )
    for command in commands:
        assert run_cmd(blank_db, command, capsys=capsys) == 0, command
    # seed_network_cli awarded 600 of the guaranteed 900 minutes.
    code, compliance = json_cmd(blank_db, capsys, "agreement compliance agree-1")
    assert code == 1 and compliance["compliant"] is False
    assert compliance["shortfall_minutes"] == 300
    code, shown = json_cmd(blank_db, capsys, "agreement show agree-1 --as-of 2028-01-01")
    assert code == 0 and shown["effective_status"] == "expired"
    assert run_cmd(blank_db, "agreement inkind-receive ink-1", capsys=capsys) == 0
    code = run_cmd(blank_db, "agreement inkind-verify ink-1")
    assert code == 1  # same actor recorded and verifies
    assert "inkind_segregation" in capsys.readouterr().err
    code, verified = json_cmd(
        blank_db, capsys, "agreement inkind-verify ink-1", actor="partner-lead"
    )
    assert code == 0 and verified["status"] == "verified"
    code, listed = json_cmd(blank_db, capsys, "agreement inkind-list --agreement agree-1")
    assert code == 0 and listed["total"] == 1
    code, overdue = json_cmd(blank_db, capsys, "milestone overdue --as-of 2027-07-01")
    assert code == 1 and overdue["overdue_count"] == 1
    code = run_cmd(blank_db, "grant status grant-1 completed")
    assert code == 1
    assert "grant_milestones_unaccepted" in capsys.readouterr().err
    assert (
        run_cmd(
            blank_db,
            "milestone submit ms-1 --evidence archive:release-1",
            capsys=capsys,
        )
        == 0
    )
    assert run_cmd(blank_db, "milestone accept ms-1", actor="finance", capsys=capsys) == 0
    code, completed = json_cmd(blank_db, capsys, "grant status grant-1 completed")
    assert code == 0 and completed["status"] == "completed"
    code, overdue = json_cmd(blank_db, capsys, "milestone overdue --as-of 2027-07-01")
    assert code == 0 and overdue["overdue_count"] == 0


def test_grant_commands_require_billing_permission(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_network_cli(blank_db, capsys)
    assert run_cmd(blank_db, "actor create boss --name Boss --role admin", capsys=capsys) == 0
    for code, role in (("money", "billing"), ("watcher", "observer")):
        command = f"actor create {code} --name {code.title()} --role {role}"
        assert run_cmd(blank_db, command, actor="boss", capsys=capsys) == 0
    create = "funding create src-1 --name Source --kind internal " "--contact-email src@example.org"
    denied = run_strict(blank_db, create, actor="watcher")
    assert denied == 1
    assert "permission_denied" in capsys.readouterr().err
    allowed = run_strict(blank_db, create, actor="money")
    assert allowed == 0
    capsys.readouterr()


def test_metrics_and_health_funding_summary(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_grant_cli(blank_db, capsys)
    assert (
        run_cmd(
            blank_db,
            "milestone create ms-old --grant grant-1 --title Old --due-on 2020-01-31",
            capsys=capsys,
        )
        == 0
    )
    code, metrics = json_cmd(blank_db, capsys, "metrics")
    assert code == 0
    funding = metrics["funding"]
    assert funding["active_grants"] == 1
    # Nothing spent yet: the full 1,200,000-cent award remains.
    assert funding["budget_remaining_cents"] == 1_200_000
    assert funding["overdue_milestones"] == 1
    assert metrics["by_status"]["grant"] == {"active": 1}
    code, health = json_cmd(blank_db, capsys, "health")
    assert code == 0 and health["schema_version"] == health["latest_schema_version"]
    assert health["funding"]["active_grants"] == 1
    assert health["counts"]["grants"] == 1
    assert health["counts"]["grant_budget_lines"] == 3


def test_summary_commands_cli(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_grant_cli(blank_db, capsys)
    code, summary = json_cmd(blank_db, capsys, "grant summary --as-of 2027-07-01")
    assert code == 0 and summary["grant_count"] == 1
    assert summary["live_budget"]["allocated_cents"] == 1_020_000
    assert summary["next_reports"][0]["next_report_due_on"] == "2027-12-31"
    code, spending = json_cmd(blank_db, capsys, "expenditure summary grant-1")
    assert code == 0 and spending["spent_cents"] == 0
    seed_agreement_cli(blank_db, capsys)
    code, agreements = json_cmd(blank_db, capsys, "agreement summary --as-of 2027-06-01")
    assert code == 0 and agreements["active_count"] == 1
    assert agreements["agreements"][0]["allocated_minutes_total"] == 600


def test_funding_milestone_pending_cli(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_grant_cli(blank_db, capsys)
    code, funding = json_cmd(blank_db, capsys, "funding summary")
    assert code == 0 and funding["source_count"] == 1
    assert funding["sources"][0]["live_grants"] == 1
    code, milestones = json_cmd(
        blank_db, capsys, "milestone summary --grant grant-1 --as-of 2027-07-01"
    )
    assert code == 0 and milestones["total"] == 0
    assert milestones["next_due"] is None
    assert (
        run_cmd(
            blank_db,
            "expenditure create exp-1 --grant grant-1 --category personnel "
            "--amount 10.00 --spent-on 2027-02-01 --payee Payroll "
            "--description Salary",
            capsys=capsys,
        )
        == 0
    )
    code, pending = json_cmd(
        blank_db, capsys, "expenditure pending --as-of 2027-03-01 --older-than-days 3650"
    )
    assert code == 0 and pending["pending_count"] == 1
    assert pending["stale_count"] == 0


def test_grant_forecast_cli_exit_code(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_grant_cli(blank_db, capsys)
    code, forecast = json_cmd(blank_db, capsys, "grant forecast grant-1 --as-of 2027-03-01")
    assert code == 0 and forecast["overrun_count"] == 0
    assert forecast["grant_code"] == "grant-1"
    assert forecast["period_days"] == 365


def test_agreement_expiring_cli(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_grant_cli(blank_db, capsys)
    seed_agreement_cli(blank_db, capsys)
    code, report = json_cmd(
        blank_db, capsys, "agreement expiring --as-of 2027-07-01 --within-days 90"
    )
    assert code == 0 and report["expiring_count"] == 0
    code, report = json_cmd(
        blank_db, capsys, "agreement expiring --as-of 2027-07-01 --within-days 183"
    )
    assert code == 1 and report["expiring_count"] == 1
    assert report["agreements"][0]["days_until_expiry"] == 183


def test_budget_list_cli_enriched(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_grant_cli(blank_db, capsys)
    code, payload = json_cmd(blank_db, capsys, "grant budget grant-1")
    assert code == 0
    lines = {row["category"]: row for row in payload["records"]}
    assert lines["personnel"]["allocated_cents"] == 600_000
    assert lines["personnel"]["spent_cents"] == 0
    assert lines["personnel"]["remaining_cents"] == 600_000
    assert lines["overhead"]["remaining_cents"] == 120_000
    assert lines["equipment"]["pending_cents"] == 0


def test_grant_forecast_overrun_cli(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_grant_cli(blank_db, capsys)
    create = (
        "expenditure create exp-1 --grant grant-1 --category personnel "
        "--amount 3000.00 --spent-on 2027-06-15 --payee Payroll "
        "--description Salary"
    )
    assert run_cmd(blank_db, create, capsys=capsys) == 0
    approve = "expenditure approve exp-1"
    assert run_cmd(blank_db, approve, actor="finance-lead", capsys=capsys) == 0
    code, forecast = json_cmd(blank_db, capsys, "grant forecast grant-1 --as-of 2027-07-01")
    # ceil(300000 * 365 / 181) = 604973 > 600000 allocated.
    assert code == 1 and forecast["overrun_count"] == 1
    personnel = forecast["categories"][2]
    assert personnel["category"] == "personnel"
    assert personnel["projected_final_cents"] == 604_973
    assert personnel["variance_cents"] == -4_973


def test_milestone_summary_by_grant_cli(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_grant_cli(blank_db, capsys)
    create = "milestone create ms-1 --grant grant-1 --title Release --due-on 2027-06-30"
    assert run_cmd(blank_db, create, capsys=capsys) == 0
    code, summary = json_cmd(blank_db, capsys, "milestone summary --as-of 2027-07-01")
    assert code == 0 and summary["overdue"] == 1
    assert summary["by_grant"][0]["grant_code"] == "grant-1"
    assert summary["by_grant"][0]["earliest_open_due_on"] == "2027-06-30"
    assert summary["next_due"] is None
