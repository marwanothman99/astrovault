from pathlib import Path

import pytest

from tests.conftest import SITE_CMD, TELESCOPE_CMD, run_cmd, run_json


def seed_network(db: Path) -> None:
    commands = [
        SITE_CMD,
        TELESCOPE_CMD,
        'institution create astro-inst --name "Astronomy Institute"',
        "investigator create pi-1 --institution astro-inst --name Pat"
        " --email pi-1@example.org --role principal-investigator",
        "investigator create co-1 --institution astro-inst --name Co"
        " --email co-1@example.org --role co-investigator",
        "investigator create rev-1 --institution astro-inst --name Rev"
        " --email rev-1@example.org --role observer",
    ]
    for command in commands:
        assert run_cmd(db, command) == 0, command


def test_proposal_round_end_to_end(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_network(blank_db)
    capsys.readouterr()
    assert (
        run_cmd(
            blank_db,
            "cycle create cycle-2027a --name 2027A --starts-on 2027-02-01"
            " --ends-on 2027-07-31 --min-reviews 1 --max-requested-hours 100",
        )
        == 0
    )
    assert "draft" in capsys.readouterr().out
    assert (
        run_cmd(
            blank_db,
            "proposal create prop-1 --cycle cycle-2027a --pi pi-1"
            ' --title "Exoplanet transits" --abstract "We observe."'
            " --science-category exoplanets --requested-hours 40",
        )
        == 0
    )
    capsys.readouterr()
    assert run_cmd(blank_db, "proposal add-co-investigator prop-1 --investigator co-1") == 0
    payload = run_json(blank_db, capsys, "proposal list-co-investigators prop-1")
    assert payload["total"] == 1
    assert payload["records"][0]["investigator_code"] == "co-1"
    assert run_cmd(blank_db, "cycle status cycle-2027a open") == 0
    capsys.readouterr()
    assert run_cmd(blank_db, "proposal submit prop-1") == 0
    assert "submitted" in capsys.readouterr().out
    assert run_cmd(blank_db, "cycle status cycle-2027a review") == 0
    capsys.readouterr()
    # Segregation of duties through the CLI: PI reviewing own proposal, exit 1.
    assert (
        run_cmd(
            blank_db,
            "review add --proposal prop-1 --reviewer pi-1 --score 10" " --recommendation accept",
        )
        == 1
    )
    assert "reviewer_conflict_of_interest" in capsys.readouterr().err
    assert (
        run_cmd(
            blank_db,
            "review add --proposal prop-1 --reviewer rev-1 --score 9"
            " --recommendation accept --comment Strong",
        )
        == 0
    )
    assert run_json(blank_db, capsys, "review list --proposal prop-1")["total"] == 1
    assert run_cmd(blank_db, "proposal decide prop-1 accepted") == 0
    assert "accepted" in capsys.readouterr().out
    assert run_cmd(blank_db, "allocation award --proposal prop-1 --telescope tel-1 --hours 30") == 0
    assert "awarded" in capsys.readouterr().out
    # Over-cap award is a conflict, exit 1.
    assert run_cmd(blank_db, "allocation award --proposal prop-1 --telescope tel-1 --hours 20") == 1
    assert "allocation_exceeds_requested" in capsys.readouterr().err
    payload = run_json(blank_db, capsys, "allocation list --proposal prop-1")
    assert payload["total"] == 1
    assert run_cmd(blank_db, f"allocation decline {payload['records'][0]['id']}") == 0
    assert "declined" in capsys.readouterr().out
    assert run_json(blank_db, capsys, "cycle list")["records"][0]["status"] == "review"
    assert run_json(blank_db, capsys, "proposal show prop-1")["status"] == "accepted"
    assert run_cmd(blank_db, "cycle show cycle-2027a") == 0
    capsys.readouterr()


def test_proposal_cli_exit_codes(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_network(blank_db)
    capsys.readouterr()
    # Unknown cycle: not found, exit 1.
    assert run_cmd(blank_db, "cycle show nowhere") == 1
    assert "cycle_not_found" in capsys.readouterr().err
    # Bad date range: validation, exit 2.
    assert (
        run_cmd(
            blank_db,
            "cycle create cycle-bad --name Bad --starts-on 2027-07-31"
            " --ends-on 2027-02-01 --max-requested-hours 10",
        )
        == 2
    )
    assert "invalid_date_range" in capsys.readouterr().err
    assert (
        run_cmd(
            blank_db,
            "cycle create cycle-2027a --name 2027A --starts-on 2027-02-01"
            " --ends-on 2027-07-31 --max-requested-hours 100",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run_cmd(
            blank_db,
            "proposal create prop-1 --cycle cycle-2027a --pi pi-1 --title T"
            " --science-category stellar --requested-hours 5",
        )
        == 0
    )
    capsys.readouterr()
    # Withdraw from draft works; withdrawing again is invalid state, exit 1.
    assert run_cmd(blank_db, "proposal withdraw prop-1") == 0
    capsys.readouterr()
    assert run_cmd(blank_db, "proposal withdraw prop-1") == 1
    assert "already_in_state" in capsys.readouterr().err
    assert run_json(blank_db, capsys, "proposal list --cycle cycle-2027a")["total"] == 1
