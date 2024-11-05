import json
from pathlib import Path

import pytest

from astrovault.cli import main
from astrovault.health import health
from astrovault.metrics import metrics
from astrovault.store import Store
from astrovault.structured_log import logging_enabled
from tests.test_proposals import open_cycle, seed_proposal


def test_metrics_counts_by_status(store: Store, cycle_store: Store, people_store: Store) -> None:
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


def test_metrics_command(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--db", str(blank_db), "--json", "metrics"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["totals"]["site"] == 0
    assert payload["by_status"]["proposal"] == {}


def test_structured_logging_flag(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--db", str(blank_db), "--log-json", "health"]) == 0
    captured = capsys.readouterr()
    lines = [json.loads(line) for line in captured.err.splitlines()]
    assert [line["event"] for line in lines] == ["command_start", "command_finish"]
    assert lines[0]["command"] == "health"
    assert lines[1]["exit_code"] == 0
    assert lines[1]["duration_ms"] >= 0
    # Nothing sensitive rides along: no actor, no database path.
    assert "ops" not in captured.err
    assert str(blank_db) not in captured.err


def test_structured_logging_env_and_failure(
    blank_db: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ASTROVAULT_LOG_JSON", "1")
    assert logging_enabled(False) is True
    assert main(["--db", str(blank_db), "site", "show", "nowhere"]) == 1
    captured = capsys.readouterr()
    events = [json.loads(line) for line in captured.err.splitlines() if line.startswith("{")]
    assert events[-1]["event"] == "command_finish"
    assert events[-1]["command"] == "site show"
    assert events[-1]["exit_code"] == 1
    monkeypatch.delenv("ASTROVAULT_LOG_JSON")
    assert logging_enabled(False) is False
    assert logging_enabled(True) is True
    assert main(["--db", str(blank_db), "health"]) == 0
    assert capsys.readouterr().err == ""


def test_health_verifies_database(store: Store) -> None:
    report = health(store)
    assert report["status"] == "ok"
    checks = report["checks"]
    assert isinstance(checks, dict)
    assert checks["integrity_check"] == "ok"
    assert checks["foreign_key_violations"] == 0
    assert checks["schema_current"] is True
    assert checks["journal_mode"] == "wal"


def test_health_degraded_on_foreign_key_violation(blank_db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    with Store(blank_db) as store:
        store.conn.execute("PRAGMA foreign_keys = OFF")
        store.conn.execute(
            "INSERT INTO investigators(code, institution_code, full_name, email, role, "
            "status, created_at, updated_at) VALUES "
            "('ghost-1', 'no-such-inst', 'Ghost', 'g@example.org', 'observer', "
            "'active', 't', 't')"
        )
        report = health(store)
    assert report["status"] == "degraded"
    checks = report["checks"]
    assert isinstance(checks, dict) and checks["foreign_key_violations"] == 1
    # The CLI still prints the report but exits 1.
    assert main(["--db", str(blank_db), "--json", "health"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "degraded"


def test_health_degraded_on_schema_version_drift(store: Store) -> None:
    store.conn.execute("INSERT INTO schema_migrations(version, applied_at) VALUES (99, 't')")
    report = health(store)
    assert report["status"] == "degraded"
    checks = report["checks"]
    assert isinstance(checks, dict) and checks["schema_current"] is False


def test_metrics_and_health_cover_data_entities(store: Store) -> None:
    from tests.test_archive_reports import seed_archive

    seed_archive(store)  # 2 archived, 1 produced, 1 withdrawn; tape-1 holds 3000 bytes
    result = metrics(store)
    by_status = result["by_status"]
    assert isinstance(by_status, dict)
    assert by_status["product"] == {"archived": 2, "produced": 1, "withdrawn": 1}
    assert by_status["exposure"] == {"captured": 1}
    assert by_status["archive_location"] == {"active": 1}
    assert by_status["calibration_plan"] == {}
    assert result["archive_used_bytes"] == 3000
    assert result["archive_capacity_bytes"] == 10_000_000
    report = health(store)
    counts = report["counts"]
    assert isinstance(counts, dict)
    assert counts["products"] == 4
    assert counts["exposures"] == 1
    assert counts["archive_locations"] == 1
    assert counts["calibration_plans"] == 0


def test_metrics_and_health_cover_safety_state(store: Store) -> None:
    from astrovault.maintenance import set_maintenance_status
    from tests.test_incidents import report
    from tests.test_interlocks import engage
    from tests.test_maintenance import make_window, seed_assets

    seed_assets(store)
    make_window(store, "active-work")
    set_maintenance_status(store, actor="ops-lead", code="active-work", status="active")
    engage(store)
    report(store, severity="critical")
    result = metrics(store)
    by_status = result["by_status"]
    assert isinstance(by_status, dict)
    assert by_status["maintenance_window"] == {"active": 1}
    assert by_status["safety_interlock"] == {"engaged": 1}
    assert by_status["incident"] == {"open": 1}
    assert result["safety"] == {
        "open_incidents": 1,
        "engaged_interlocks": 1,
        "active_maintenance_windows": 1,
        "planned_maintenance_windows": 0,
    }
    report_health = health(store)
    assert report_health["status"] == "ok"  # safety state is not DB degradation
    assert report_health["safety"] == result["safety"]
    counts = report_health["counts"]
    assert isinstance(counts, dict)
    assert counts["incidents"] == 1 and counts["environmental_readings"] == 0


def test_metrics_and_health_cover_billing_state(store: Store) -> None:
    from astrovault.credits import open_credit_account, post_credit_transaction
    from astrovault.invoice_lines import add_invoice_line
    from astrovault.invoices import create_invoice, issue_invoice
    from tests.test_maintenance import seed_assets
    from tests.test_visitor_programs import book, open_program

    seed_assets(store)
    open_program(store, capacity=4)
    book(store, "bk-1", 4)  # fills the program: open_programs counts full too
    open_credit_account(store, actor="ops-lead", institution_code="astro-inst")
    post_credit_transaction(
        store, actor="ops-lead", institution_code="astro-inst", delta_minutes=900, kind="grant"
    )
    create_invoice(store, actor="ops-lead", code="inv-1", institution_code="astro-inst")
    add_invoice_line(
        store,
        actor="ops-lead",
        invoice_code="inv-1",
        description="Time",
        quantity=1,
        unit_price="240.00",
    )
    issue_invoice(
        store, actor="ops-lead", code="inv-1", issued_on="2020-01-01", due_on="2020-01-31"
    )
    result = metrics(store)
    by_status = result["by_status"]
    assert isinstance(by_status, dict)
    assert by_status["visitor_program"] == {"full": 1}
    assert by_status["booking"] == {"confirmed": 1}
    assert by_status["invoice"] == {"issued": 1}
    expected_billing = {
        "open_programs": 1,
        "outstanding_invoice_cents": 24_000,
        "overdue_invoices": 1,  # due in 2020, still unpaid
        "credit_minutes_total": 900,
    }
    assert result["billing"] == expected_billing
    report = health(store)
    assert report["status"] == "ok"  # billing state is not DB degradation
    assert report["billing"] == expected_billing
    counts = report["counts"]
    assert isinstance(counts, dict)
    assert counts["visitor_programs"] == 1 and counts["bookings"] == 1
    assert counts["invoices"] == 1 and counts["invoice_lines"] == 1
    assert counts["credit_accounts"] == 1 and counts["credit_transactions"] == 1
    assert counts["invoice_payments"] == 0


def test_metrics_and_health_tac_counts(store: Store) -> None:
    from tests.test_tac_panels import seed_panel, seed_tac

    seed_tac(store)
    seed_panel(store)
    result = metrics(store)
    tac = result["tac"]
    assert isinstance(tac, dict)
    assert tac["active_panels"] == 1 and tac["assigned_reviews"] == 0
    assert tac["pending_extensions"] == 0 and tac["embargoed_products"] == 0
    by_status = result["by_status"]
    assert isinstance(by_status, dict)
    assert by_status["panel"] == {"active": 1}
    report = health(store)
    counts = report["counts"]
    assert isinstance(counts, dict)
    assert counts["panels"] == 1 and counts["panel_members"] == 5
    assert report["tac"] == tac
