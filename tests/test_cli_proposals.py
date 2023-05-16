import json
from pathlib import Path

import pytest

from astrovault.cli import main


def run(db: Path, *argv: str) -> int:
    return main(["--db", str(db), "--actor", "ops", *argv])


def seed_network(db: Path) -> None:
    assert (
        run(
            db,
            "site",
            "create",
            "cerro-alto",
            "--name",
            "Cerro Alto",
            "--latitude",
            "-30.2",
            "--longitude",
            "-70.7",
            "--elevation-m",
            "2200",
        )
        == 0
    )
    assert (
        run(
            db,
            "telescope",
            "create",
            "tel-1",
            "--site",
            "cerro-alto",
            "--name",
            "Reflector",
            "--aperture-m",
            "2.2",
            "--focal-ratio",
            "8",
            "--mount",
            "equatorial",
        )
        == 0
    )
    assert run(db, "institution", "create", "astro-inst", "--name", "Astronomy Institute") == 0
    for code, role in (
        ("pi-1", "principal-investigator"),
        ("co-1", "co-investigator"),
        ("rev-1", "observer"),
    ):
        assert (
            run(
                db,
                "investigator",
                "create",
                code,
                "--institution",
                "astro-inst",
                "--name",
                f"Person {code}",
                "--email",
                f"{code}@example.org",
                "--role",
                role,
            )
            == 0
        )


def test_proposal_round_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    seed_network(db)
    capsys.readouterr()
    assert (
        run(
            db,
            "cycle",
            "create",
            "cycle-2027a",
            "--name",
            "2027A",
            "--starts-on",
            "2027-02-01",
            "--ends-on",
            "2027-07-31",
            "--min-reviews",
            "1",
            "--max-requested-hours",
            "100",
        )
        == 0
    )
    assert "draft" in capsys.readouterr().out
    assert (
        run(
            db,
            "proposal",
            "create",
            "prop-1",
            "--cycle",
            "cycle-2027a",
            "--pi",
            "pi-1",
            "--title",
            "Exoplanet transits",
            "--abstract",
            "We observe.",
            "--science-category",
            "exoplanets",
            "--requested-hours",
            "40",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "proposal", "add-co-investigator", "prop-1", "--investigator", "co-1") == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "proposal", "list-co-investigators", "prop-1"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total"] == 1
    assert payload["records"][0]["investigator_code"] == "co-1"
    assert run(db, "cycle", "status", "cycle-2027a", "open") == 0
    capsys.readouterr()
    assert run(db, "proposal", "submit", "prop-1") == 0
    assert "submitted" in capsys.readouterr().out
    assert run(db, "cycle", "status", "cycle-2027a", "review") == 0
    capsys.readouterr()
    # Segregation of duties through the CLI: PI reviewing own proposal, exit 1.
    assert (
        run(
            db,
            "review",
            "add",
            "--proposal",
            "prop-1",
            "--reviewer",
            "pi-1",
            "--score",
            "10",
            "--recommendation",
            "accept",
        )
        == 1
    )
    assert "reviewer_conflict_of_interest" in capsys.readouterr().err
    assert (
        run(
            db,
            "review",
            "add",
            "--proposal",
            "prop-1",
            "--reviewer",
            "rev-1",
            "--score",
            "9",
            "--recommendation",
            "accept",
            "--comment",
            "Strong.",
        )
        == 0
    )
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "review", "list", "--proposal", "prop-1"]) == 0
    assert json.loads(capsys.readouterr().out)["total"] == 1
    assert run(db, "proposal", "decide", "prop-1", "accepted") == 0
    assert "accepted" in capsys.readouterr().out
    assert (
        run(
            db,
            "allocation",
            "award",
            "--proposal",
            "prop-1",
            "--telescope",
            "tel-1",
            "--hours",
            "30",
        )
        == 0
    )
    assert "awarded" in capsys.readouterr().out
    # Over-cap award is a conflict, exit 1.
    assert (
        run(
            db,
            "allocation",
            "award",
            "--proposal",
            "prop-1",
            "--telescope",
            "tel-1",
            "--hours",
            "20",
        )
        == 1
    )
    assert "allocation_exceeds_requested" in capsys.readouterr().err
    assert main(["--db", str(db), "--json", "allocation", "list", "--proposal", "prop-1"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total"] == 1
    allocation_id = payload["records"][0]["id"]
    assert run(db, "allocation", "decline", str(allocation_id)) == 0
    assert "declined" in capsys.readouterr().out
    assert main(["--db", str(db), "--json", "cycle", "list"]) == 0
    assert json.loads(capsys.readouterr().out)["records"][0]["status"] == "review"
    assert main(["--db", str(db), "--json", "proposal", "show", "prop-1"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "accepted"
    assert run(db, "cycle", "show", "cycle-2027a") == 0
    capsys.readouterr()


def test_proposal_cli_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    seed_network(db)
    capsys.readouterr()
    # Unknown cycle: not found, exit 1.
    assert run(db, "cycle", "show", "nowhere") == 1
    assert "cycle_not_found" in capsys.readouterr().err
    # Bad date range: validation, exit 2.
    assert (
        run(
            db,
            "cycle",
            "create",
            "cycle-bad",
            "--name",
            "Bad",
            "--starts-on",
            "2027-07-31",
            "--ends-on",
            "2027-02-01",
            "--max-requested-hours",
            "10",
        )
        == 2
    )
    assert "invalid_date_range" in capsys.readouterr().err
    # Withdraw from draft works; withdrawing again is invalid state, exit 1.
    assert (
        run(
            db,
            "cycle",
            "create",
            "cycle-2027a",
            "--name",
            "2027A",
            "--starts-on",
            "2027-02-01",
            "--ends-on",
            "2027-07-31",
            "--max-requested-hours",
            "100",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            db,
            "proposal",
            "create",
            "prop-1",
            "--cycle",
            "cycle-2027a",
            "--pi",
            "pi-1",
            "--title",
            "T",
            "--science-category",
            "stellar",
            "--requested-hours",
            "5",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "proposal", "withdraw", "prop-1") == 0
    capsys.readouterr()
    assert run(db, "proposal", "withdraw", "prop-1") == 1
    assert "already_in_state" in capsys.readouterr().err
    assert main(["--db", str(db), "--json", "proposal", "list", "--cycle", "cycle-2027a"]) == 0
    assert json.loads(capsys.readouterr().out)["total"] == 1
