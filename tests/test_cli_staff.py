"""CLI end-to-end for staff, shifts, swaps, on-call, handovers, night log."""

from pathlib import Path

import pytest

from astrovault.cli import build_parser, main
from tests.conftest import json_cmd, run_cmd

SETUP = (
    'site create cerro-alto --name "Cerro Alto" --latitude -30.2 --longitude -70.7 '
    "--elevation-m 2200",
    "staff create op-1 --name Olive --email op-1@example.org --role operator "
    "--home-site cerro-alto",
    "staff create op-2 --name Erin --email op-2@example.org --role engineer",
    "staff create mgr-1 --name Mara --email mgr-1@example.org --role manager",
)


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    path = tmp_path / "n.db"
    for command in SETUP:
        assert run_cmd(path, command) == 0, command
    return path


def test_staff_and_certification_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, payload = json_cmd(db, capsys, "staff show op-1")
    assert code == 0 and payload["max_shift_minutes"] == 720
    assert (
        run_cmd(
            db,
            "staff certify --staff op-1 --certification dome-operations "
            "--issued-on 2027-01-01 --expires-on 2027-12-31",
        )
        == 0
    )
    code, payload = json_cmd(db, capsys, "staff certifications --staff op-1 --as-of 2028-01-01")
    assert code == 0 and payload["records"][0]["certification_status"] == "expired"
    code, payload = json_cmd(db, capsys, "staff list --role operator")
    assert payload["total"] == 1 and payload["records"][0]["code"] == "op-1"
    assert run_cmd(db, "staff status op-2 on-leave") == 0
    assert run_cmd(db, "staff status op-2 active") == 0
    # Duplicate email is a conflict (exit 1), bad role is argparse (exit 2 via SystemExit).
    assert (
        run_cmd(db, "staff create op-9 --name Copy --email op-1@example.org " "--role operator")
        == 1
    )
    with pytest.raises(SystemExit) as caught:
        main(
            [
                "--db",
                str(db),
                "--actor",
                "ops",
                "staff",
                "create",
                "op-9",
                "--name",
                "X",
                "--email",
                "x@example.org",
                "--role",
                "captain",
            ]
        )
    assert caught.value.code == 2


def test_shift_coverage_and_oncall_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cmd(db, "shift set-requirement --site cerro-alto --kind night --min-staff 1") == 0
    code, payload = json_cmd(
        db, capsys, "shift coverage --site cerro-alto --date 2027-03-01 --kind night"
    )
    assert code == 1 and payload["understaffed"] is True  # partial answer
    assert (
        run_cmd(
            db,
            "shift create shift-1 --site cerro-alto --staff op-1 --kind night "
            "--starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-02T04:00:00Z",
        )
        == 0
    )
    code, payload = json_cmd(db, capsys, "shift coverage --site cerro-alto --date 2027-03-01")
    assert code == 0 and payload["understaffed"] is False
    code, payload = json_cmd(db, capsys, "shift list --staff op-1 --kind night")
    assert payload["total"] == 1 and payload["records"][0]["duration_minutes"] == 480
    # Overlapping shift for op-1 conflicts.
    assert (
        run_cmd(
            db,
            "shift create shift-2 --site cerro-alto --staff op-1 --kind day "
            "--starts-at 2027-03-02T00:00:00Z --ends-at 2027-03-02T04:00:00Z",
        )
        == 1
    )
    assert (
        run_cmd(
            db,
            "shift create oc-1 --site cerro-alto --staff op-2 --kind on-call "
            "--starts-at 2027-03-01T00:00:00Z --ends-at 2027-03-01T12:00:00Z",
        )
        == 0
    )
    code, payload = json_cmd(db, capsys, "oncall at --site cerro-alto --at 2027-03-01T06:00:00Z")
    assert code == 0 and payload["staff_codes"] == ["op-2"]
    code, payload = json_cmd(db, capsys, "oncall at --site cerro-alto --at 2027-03-01T18:00:00Z")
    assert code == 1 and payload["covered"] is False
    code, payload = json_cmd(db, capsys, "oncall next --site cerro-alto --at 2027-03-01T18:00:00Z")
    assert code == 1 and payload["found"] is False
    code, payload = json_cmd(
        db,
        capsys,
        "oncall gaps --site cerro-alto --from 2027-03-01T00:00:00Z --to 2027-03-02T00:00:00Z",
    )
    assert code == 1 and payload["gap_minutes"] == 720
    code, payload = json_cmd(db, capsys, "shift requirements --site cerro-alto")
    assert payload["total"] == 1


def test_swap_cli_segregation(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run_cmd(
            db,
            "shift create shift-1 --site cerro-alto --staff op-1 --kind night "
            "--starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-02T04:00:00Z",
        )
        == 0
    )
    assert (
        run_cmd(
            db,
            "swap request swap-1 --shift shift-1 --requested-by op-1 "
            "--replacement op-2 --reason family",
            actor="op-1",
        )
        == 0
    )
    # The requester cannot approve their own swap.
    assert run_cmd(db, "swap approve swap-1", actor="op-1") == 1
    code, payload = json_cmd(db, capsys, "swap approve swap-1", actor="mgr-1")
    assert code == 0 and payload["status"] == "approved"
    code, payload = json_cmd(db, capsys, "shift show shift-1")
    assert payload["staff_code"] == "op-2"
    code, payload = json_cmd(db, capsys, "swap list --status approved")
    assert payload["total"] == 1


def test_handover_and_nightlog_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run_cmd(
            db,
            "handover create ho-1 --site cerro-alto --outgoing op-1 "
            '--incoming op-2 --summary "Shutter stiff"',
        )
        == 0
    )
    code, item = json_cmd(
        db,
        capsys,
        'handover add-item ho-1 --text "Laser fault" --severity critical',
    )
    assert code == 0 and item["status"] == "open"
    assert run_cmd(db, "handover close ho-1") == 1  # unacknowledged critical
    assert run_cmd(db, f"handover acknowledge {item['id']} --by op-2", actor="op-2") == 0
    code, payload = json_cmd(db, capsys, "handover items ho-1")
    assert payload["total"] == 1 and payload["records"][0]["acknowledged_by"] == "op-2"
    assert run_cmd(db, "handover close ho-1") == 0
    code, payload = json_cmd(db, capsys, "handover list --status closed")
    assert payload["total"] == 1 and payload["records"][0]["open_item_count"] == 1

    code, entry = json_cmd(
        db,
        capsys,
        "nightlog add --site cerro-alto --author op-1 --category observation "
        '--text "Opened 20:05" --date 2027-03-01',
    )
    assert code == 0 and entry["is_correction"] is False
    code, correction = json_cmd(
        db,
        capsys,
        'nightlog add --site cerro-alto --author op-2 --category weather '
        f'--text "Correction: opened 20:15" --date 2027-03-01 --corrects {entry["id"]}',
    )
    assert correction["is_correction"] is True
    code, payload = json_cmd(db, capsys, "nightlog list --site cerro-alto --date 2027-03-01")
    assert payload["total"] == 2
    code, payload = json_cmd(db, capsys, f"nightlog show {entry['id']}")
    assert payload["corrected_by_entry_ids"] == [correction["id"]]
    # The night log surface has no mutation commands at all.
    parser = build_parser()
    actions = {
        action.dest: action
        for action in parser._actions
        if hasattr(action, "choices") and action.choices
    }
    nightlog_parser = actions["command"].choices["nightlog"]
    sub = next(
        action
        for action in nightlog_parser._actions
        if hasattr(action, "choices") and action.choices
    )
    assert set(sub.choices) == {"add", "show", "list"}


def test_mutations_require_actor(db: Path) -> None:
    assert (
        main(
            [
                "--db",
                str(db),
                "staff",
                "create",
                "op-9",
                "--name",
                "X",
                "--email",
                "x@example.org",
                "--role",
                "operator",
            ]
        )
        == 2
    )
