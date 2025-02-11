"""CLI end-to-end: funding, grant, expenditure, agreement, milestone."""

from pathlib import Path

import pytest

from astrovault.cli import main
from astrovault.schema import LATEST_VERSION
from tests.conftest import (
    json_cmd,
    run_cmd,
    seed_network_cli,
    store_at_latest,
    store_at_schema,
    table_names,
)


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
    assert (
        run_cmd(
            blank_db, "actor create money --name Money --role billing", actor="boss", capsys=capsys
        )
        == 0
    )
    assert (
        run_cmd(
            blank_db,
            "actor create watcher --name Watcher --role observer",
            actor="boss",
            capsys=capsys,
        )
        == 0
    )
    create = [
        "funding",
        "create",
        "src-1",
        "--name",
        "Source",
        "--kind",
        "internal",
        "--contact-email",
        "src@example.org",
    ]
    denied = main(["--db", str(blank_db), "--actor", "watcher", "--strict-actors", *create])
    assert denied == 1
    assert "permission_denied" in capsys.readouterr().err
    allowed = main(["--db", str(blank_db), "--actor", "money", "--strict-actors", *create])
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
    assert code == 0 and health["schema_version"] == LATEST_VERSION
    assert health["funding"]["active_grants"] == 1
    assert health["counts"]["grants"] == 1
    assert health["counts"]["grant_budget_lines"] == 3


def test_migration_14_upgrade_preserves_existing_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "upgrade.db"
    with store_at_schema(path, monkeypatch, 13) as store:
        assert store.schema_version() == 13
        assert "grants" not in table_names(store)
        store.conn.execute(
            "INSERT INTO institutions(code, name, created_at, updated_at) "
            "VALUES ('astro-inst', 'Institute', 't', 't')"
        )
    with store_at_latest(path, monkeypatch) as store:
        assert store.schema_version() == LATEST_VERSION == 14
        assert {
            "funding_sources",
            "grants",
            "grant_budget_lines",
            "expenditures",
            "partner_agreements",
            "inkind_contributions",
            "grant_milestones",
        } <= table_names(store)
        assert store.exists("institutions", "astro-inst")
        from astrovault.funding_sources import create_funding_source

        source = create_funding_source(
            store,
            actor="ops",
            code="src-1",
            name="Source",
            kind="internal",
            contact_email="src@example.org",
        )
        assert source["status"] == "active"
