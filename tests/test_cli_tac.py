"""CLI end-to-end: panel, assignment, ltp, and rights groups."""

from pathlib import Path

import pytest

from tests.conftest import json_cmd, run_cmd

SETUP = (
    'institution create astro-inst --name "Astronomy Institute"',
    'institution create other-inst --name "Other Institute"',
    "investigator create pi-1 --institution astro-inst --name Pat "
    "--email pi-1@example.org --role principal-investigator",
    "investigator create chair-1 --institution astro-inst --name Chandra "
    "--email chair-1@example.org --role observer",
    "investigator create rev-1 --institution astro-inst --name Rue "
    "--email rev-1@example.org --role observer",
    "investigator create rev-2 --institution other-inst --name Rae "
    "--email rev-2@example.org --role observer",
    "investigator create rev-3 --institution astro-inst --name Rio "
    "--email rev-3@example.org --role observer",
    "cycle create cycle-2027a --name 2027A --starts-on 2027-02-01 "
    "--ends-on 2027-07-31 --min-reviews 2 --max-requested-hours 100 "
    "--proprietary-months 6",
    "cycle status cycle-2027a open",
    "ltp create ltp-1 --pi pi-1 --title Survey --cycles-span 3 " "--total-requested-hours 200",
    "proposal create prop-1 --cycle cycle-2027a --pi pi-1 --title Transits "
    "--abstract We-observe --science-category exoplanets --requested-hours 40 "
    "--program ltp-1",
    "proposal submit prop-1",
    "panel create panel-exo --cycle cycle-2027a --name Exoplanets "
    "--chair chair-1 --science-category exoplanets",
    "panel add-member panel-exo --investigator rev-1",
    "panel add-member panel-exo --investigator rev-2",
    "panel add-member panel-exo --investigator rev-3",
    "panel status panel-exo active",
)


def seed_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for command in SETUP:
        assert run_cmd(db, command, capsys=capsys) == 0, command


def test_cli_panel_assignment_recommendation_decide(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_cli(blank_db, capsys)
    code, panel = json_cmd(blank_db, capsys, "panel show panel-exo")
    assert code == 0 and panel["status"] == "active"
    code, members = json_cmd(blank_db, capsys, "panel members panel-exo")
    assert code == 0 and members["total"] == 4
    # Conflict declaration blocks rev-3 via the PI institution.
    assert (
        run_cmd(
            blank_db,
            "panel declare-conflict panel-exo --investigator rev-3 "
            "--institution astro-inst --reason same-institution",
            capsys=capsys,
        )
        == 0
    )
    code, result = json_cmd(
        blank_db, capsys, "assignment auto-assign --panel panel-exo --due-on 2027-03-01"
    )
    assert code == 0 and result["assigned_count"] == 2 and result["unassignable_count"] == 0
    reviewers = {row["reviewer_code"] for row in result["assigned"]}
    assert reviewers == {"chair-1", "rev-1"}  # least-loaded, code order, rev-3 conflicted
    code, listing = json_cmd(blank_db, capsys, "assignment list --panel panel-exo")
    assert code == 0 and listing["total"] == 2
    # Reviews, completion, recommendation, quorum (2 of 4), decision.
    assert run_cmd(blank_db, "cycle status cycle-2027a review", capsys=capsys) == 0
    for reviewer in ("chair-1", "rev-1"):
        assert (
            run_cmd(
                blank_db,
                f"review add --proposal prop-1 --reviewer {reviewer} "
                "--score 8 --recommendation accept",
                capsys=capsys,
            )
            == 0
        )
    for row in result["assigned"]:
        assert run_cmd(blank_db, f"assignment complete {row['id']}", capsys=capsys) == 0
    code, rec = json_cmd(
        blank_db,
        capsys,
        "panel recommend panel-exo --proposal prop-1 "
        "--recommended-minutes 1500 --rank 1 --rationale strong",
    )
    assert code == 0 and rec["status"] == "draft"
    assert run_cmd(blank_db, f"panel finalise-recommendation {rec['id']}", capsys=capsys) == 0
    code, decided = json_cmd(blank_db, capsys, "proposal decide prop-1 accepted --panel panel-exo")
    assert code == 0 and decided["allocation_suggestion_minutes"] == 1500
    code, progress = json_cmd(blank_db, capsys, "ltp progress ltp-1")
    assert code == 0 and progress["proposals"] == 1 and progress["cycles_seen"] == 1


def test_cli_auto_assign_partial_exit_and_decline(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_cli(blank_db, capsys)
    # Buffer pushes target to 5; only four members exist.
    code, result = json_cmd(
        blank_db,
        capsys,
        "assignment auto-assign --panel panel-exo --due-on 2027-03-01 --buffer 3",
    )
    assert code == 1 and result["unassignable_count"] == 1
    assert result["assigned_count"] == 4
    first = result["assigned"][0]["id"]
    assert run_cmd(blank_db, f"assignment decline {first} --reason busy", capsys=capsys) == 0
    code, shown = json_cmd(blank_db, capsys, f"assignment show {first} --as-of 2027-03-02")
    assert code == 0 and shown["derived_status"] == "declined"


def test_cli_rights_flow(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_cli(blank_db, capsys)
    code, cycle = json_cmd(blank_db, capsys, "cycle show cycle-2027a")
    assert code == 0 and cycle["proprietary_months"] == 6
    assert (
        run_cmd(
            blank_db,
            "rights set-policy --cycle cycle-2027a --proprietary-months 12",
            capsys=capsys,
        )
        == 0
    )
    code, releases = json_cmd(blank_db, capsys, "rights releases --as-of 2027-04-01")
    assert code == 0 and releases["upcoming_count"] == 0
    code, extensions = json_cmd(blank_db, capsys, "rights extensions --status pending")
    assert code == 0 and extensions["total"] == 0
    code, programs = json_cmd(blank_db, capsys, "ltp list --pi pi-1")
    assert code == 0 and programs["total"] == 1
    assert run_cmd(blank_db, "ltp status ltp-1 terminated", capsys=capsys) == 0
    # Terminated program blocks a fresh link.
    assert (
        run_cmd(
            blank_db,
            "proposal create prop-2 --cycle cycle-2027a --pi pi-1 --title Late "
            "--abstract We-observe --science-category exoplanets "
            "--requested-hours 5 --program ltp-1",
            capsys=capsys,
        )
        == 1
    )
