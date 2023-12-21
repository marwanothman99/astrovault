"""CLI end-to-end: programs, bookings, credits, invoices, exit codes."""

from pathlib import Path

import pytest

from tests.conftest import run_cmd, run_json


def test_program_and_booking_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run_cmd(
            db,
            "program create pub-night --site cerro-alto --name PublicNight "
            "--kind public-night --starts-at 2027-04-10T20:00:00Z "
            "--ends-at 2027-04-10T23:00:00Z --capacity 3 --ticket-price 10.00 --guide pi-1",
        )
        == 0
    )
    assert run_cmd(db, "program status pub-night open") == 0
    assert (
        run_cmd(
            db,
            "booking create bk-1 --program pub-night --visitor-name Ana "
            "--visitor-email ana@example.org --party-size 3",
        )
        == 0
    )
    payload = run_json(db, capsys, "program show pub-night")
    assert payload["status"] == "full" and payload["ticket_price"] == "10.00"
    # Full without --waitlist is a conflict (exit 1); with it, waitlisted.
    assert (
        run_cmd(
            db,
            "booking create bk-2 --program pub-night --visitor-name Ben "
            "--visitor-email ben@example.org --party-size 1",
        )
        == 1
    )
    assert "program_capacity_exceeded" in capsys.readouterr().err
    assert (
        run_cmd(
            db,
            "booking create bk-2 --program pub-night --visitor-name Ben "
            "--visitor-email ben@example.org --party-size 1 --waitlist",
        )
        == 0
    )
    assert run_cmd(db, "booking cancel bk-1") == 0
    payload = run_json(db, capsys, "booking show bk-2")
    assert payload["status"] == "confirmed"  # promoted by the cancellation
    report = run_json(db, capsys, "program report pub-night")
    assert report["revenue_cents"] == 1000 and report["refunded_cents"] == 3000
    assert report["seats_available"] == 2
    assert run_cmd(db, "booking check-in bk-2 --at 2027-04-10T19:30:00Z") == 0
    assert run_cmd(db, "program status pub-night completed --at 2027-04-11T00:00:00Z") == 0
    payload = run_json(db, capsys, "booking list --program pub-night --status cancelled")
    assert payload["total"] == 1


def test_credits_and_charged_allocation_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cmd(db, "credits open --institution astro-inst") == 0
    assert (
        run_cmd(
            db,
            "credits transact --institution astro-inst --delta-minutes 900 "
            "--kind grant --reference pool",
        )
        == 0
    )
    payload = run_json(db, capsys, "credits show --institution astro-inst")
    assert payload["balance_minutes"] == 900
    # prop-1 (PI at astro-inst) already holds 10h of its 40h request.
    assert (
        run_cmd(
            db,
            "allocation award --proposal prop-1 --telescope tel-1 --hours 10 --charge-credits",
        )
        == 0
    )
    payload = run_json(db, capsys, "credits show --institution astro-inst")
    assert payload["balance_minutes"] == 300
    # 600 more minutes cannot be charged against 300 without --allow-unfunded.
    assert (
        run_cmd(
            db,
            "allocation award --proposal prop-1 --telescope tel-1 --hours 10 --charge-credits",
        )
        == 1
    )
    assert "insufficient_credit_minutes" in capsys.readouterr().err
    assert (
        run_cmd(
            db,
            "allocation award --proposal prop-1 --telescope tel-1 --hours 10 "
            "--charge-credits --allow-unfunded",
        )
        == 0
    )
    payload = run_json(db, capsys, "credits ledger --institution astro-inst")
    assert payload["total"] == 2  # grant + one charge; unfunded wrote nothing
    assert run_cmd(db, "credits verify") == 0
    # Declining the charged award (id 2) refunds its 600 minutes.
    assert run_cmd(db, "allocation decline 2") == 0
    payload = run_json(db, capsys, "credits show --institution astro-inst")
    assert payload["balance_minutes"] == 900


def test_invoice_cli_lifecycle_and_overdue(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run_cmd(
            db,
            "invoice create inv-1 --institution astro-inst --tax-rate-basis-points 1000",
        )
        == 0
    )
    assert (
        run_cmd(
            db,
            "invoice add-line inv-1 --description TelescopeTime --kind minutes "
            "--quantity-minutes 600 --unit-price 120.00 --source-allocation 1",
        )
        == 0
    )
    payload = run_json(db, capsys, "invoice show inv-1")
    assert payload["subtotal_cents"] == 120_000 and payload["tax_cents"] == 12_000
    assert payload["total"] == "1320.00"
    assert run_cmd(db, "invoice issue inv-1 --issued-on 2027-05-01 --due-on 2027-05-31") == 0
    assert run_cmd(db, "invoice overdue --as-of 2027-05-31") == 0
    assert run_cmd(db, "invoice overdue --as-of 2027-06-01") == 1  # partial answer
    assert "overdue_count" in capsys.readouterr().out
    assert (
        run_cmd(
            db,
            "invoice pay inv-1 --amount 2000.00 --paid-on 2027-05-10 --method card",
        )
        == 1
    )  # overpayment refused
    assert "invoice_overpayment" in capsys.readouterr().err
    assert (
        run_cmd(
            db,
            "invoice pay inv-1 --amount 1320.00 --paid-on 2027-05-10 "
            "--method bank-transfer --reference wire-9",
        )
        == 0
    )
    payload = run_json(db, capsys, "invoice show inv-1")
    assert payload["status"] == "paid" and payload["outstanding_cents"] == 0
    assert run_cmd(db, "invoice overdue --as-of 2027-06-01") == 0
    assert run_cmd(db, "invoice verify") == 0
    payload = run_json(db, capsys, "invoice payments inv-1")
    assert payload["total"] == 1 and payload["records"][0]["amount"] == "1320.00"
    payload = run_json(db, capsys, "metrics")
    assert payload["billing"]["outstanding_invoice_cents"] == 0
    assert payload["by_status"]["invoice"] == {"paid": 1}
