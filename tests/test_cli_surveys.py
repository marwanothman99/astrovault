"""CLI end-to-end for surveys/transients/follow-up, metrics, migration."""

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


def test_survey_transient_followup_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # db fixture: network with allocation 1 and run-1 (Mar 1 20:00-23:00).
    code, field = json_cmd(
        db,
        capsys,
        "survey-field create field-1 --name Deep --ra 12:00:00 --dec=-30:00:00 "
        "--radius-arcmin 30.5 --priority 2",
    )
    assert code == 0 and field["ra_deg"] == "180" and field["radius_arcmin"] == "30.5"
    code, program = json_cmd(
        db,
        capsys,
        "survey create survey-1 --field field-1 --telescope tel-1 --instrument cam-1 "
        "--cadence-hours 24 --visits-planned 3 --starts-on 2027-03-01 --ends-on 2027-03-10",
    )
    assert code == 0 and program["status"] == "draft"
    code, generated = json_cmd(
        db, capsys, "survey generate-visits survey-1 --starts-at 2027-03-01T20:00:00Z"
    )
    assert code == 0 and generated["created_count"] == 3
    code, again = json_cmd(
        db, capsys, "survey generate-visits survey-1 --starts-at 2027-03-01T20:00:00Z"
    )
    assert code == 0 and again["created_count"] == 0 and again["skipped_count"] == 3
    assert run_cmd(db, "survey status survey-1 active") == 0
    capsys.readouterr()
    code, visits = json_cmd(db, capsys, "survey visits survey-1")
    assert code == 0 and visits["total"] == 3
    first_id = visits["records"][0]["id"]
    code, visit = json_cmd(db, capsys, f"survey visit-status {first_id} completed --run run-1")
    assert code == 0 and visit["status"] == "completed"
    # Non-compliant (1 of 3) exits 1 with the full report.
    code, compliance = json_cmd(db, capsys, "survey compliance survey-1")
    assert code == 1 and compliance["expected_visits"] == 3
    assert compliance["completed_visits"] == 1 and compliance["compliant"] is False

    code, event = json_cmd(
        db,
        capsys,
        "transient create evt-1 --source gamma-ray-burst "
        "--discovered-at 2027-03-01T20:00:00Z --ra 06:00:00 --dec=+10:00:00 "
        "--magnitude 15 --uncertainty-arcmin 5.0",
    )
    assert code == 0 and event["priority_score"] == 650
    code, score = json_cmd(db, capsys, "transient score evt-1 --as-of 2027-03-02T06:00:00Z")
    assert code == 0 and score["priority_score"] == 640
    assert run_cmd(db, "transient status evt-1 triaged") == 0
    capsys.readouterr()
    code, classified = json_cmd(db, capsys, "transient classify evt-1 kilonova")
    assert code == 0 and classified["classification"] == "kilonova"

    code, request = json_cmd(
        db,
        capsys,
        "followup create fu-1 --event evt-1 --telescope tel-1 --instrument cam-1 "
        "--allocation 1 --requested-minutes 60 --expires-at 2027-03-05T00:00:00Z",
        actor="requester",
    )
    assert code == 0 and request["status"] == "requested"
    # Segregation: the requester cannot approve (exit 1, typed error).
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db),
                "--actor",
                "requester",
                "followup",
                "approve",
                "fu-1",
                "--at",
                "2027-03-01T21:00:00Z",
            ]
        )
        == 1
    )
    assert "followup_segregation" in capsys.readouterr().err
    code, approved = json_cmd(
        db, capsys, "followup approve fu-1 --at 2027-03-01T21:00:00Z", actor="approver"
    )
    assert code == 0 and approved["status"] == "approved"
    # Interrupt run-1 (scheduled) for the follow-up, then schedule into it.
    code, interrupted = json_cmd(
        db,
        capsys,
        "followup interrupt fu-1 --run run-1 --actual-minutes 30 "
        "--reason burst --at 2027-03-01T20:30:00Z",
        actor="safety-lead",
    )
    assert code == 0 and interrupted["interrupted_run"]["status"] == "interrupted"
    code, scheduled = json_cmd(
        db,
        capsys,
        "followup schedule fu-1 --run run-fu --starts-at 2027-03-01T21:00:00Z " "--observer pi-1",
    )
    assert code == 0 and scheduled["status"] == "scheduled"
    code, completed = json_cmd(
        db, capsys, "followup complete fu-1 --completed-at 2027-03-01T22:00:00Z"
    )
    assert code == 0 and completed["status"] == "completed"
    code, report = json_cmd(db, capsys, "followup report --as-of 2027-03-02T00:00:00Z")
    assert code == 0 and report["events"][0]["response_minutes"] == 120

    code, metrics = json_cmd(db, capsys, "metrics")
    assert code == 0
    assert metrics["surveys"]["active_survey_programs"] == 1
    assert metrics["surveys"]["open_transients"] == 1
    assert metrics["by_status"]["followup_request"] == {"completed": 1}
    assert metrics["by_status"]["run"]["interrupted"] == 1
    code, health = json_cmd(db, capsys, "health")
    assert code == 0 and health["schema_version"] == LATEST_VERSION
    assert health["counts"]["survey_visits"] == 3
    assert health["surveys"]["scheduled_survey_visits"] == 2


def test_generate_visits_conflict_exit_code(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for command in (
        "survey-field create field-1 --name Deep --ra-deg 180 --dec-deg -30 " "--radius-arcmin 10",
        "survey create survey-1 --field field-1 --telescope tel-1 "
        "--cadence-hours 24 --visits-planned 2 --starts-on 2027-03-01 "
        "--ends-on 2027-03-10",
        "maintenance create maint-1 --scope-type telescope --scope-code tel-1 "
        "--kind preventive --starts-at 2027-03-02T00:00:00Z "
        "--ends-at 2027-03-03T00:00:00Z",
    ):
        assert run_cmd(db, command) == 0, command
    capsys.readouterr()
    code, generated = json_cmd(
        db, capsys, "survey generate-visits survey-1 --starts-at 2027-03-01T20:00:00Z"
    )
    assert code == 1 and generated["created_count"] == 1
    assert generated["conflicts"][0]["reason"] == "maintenance_window"


def test_interrupt_strict_mode_permission(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_network_cli(blank_db, capsys)
    commands = [
        "transient create evt-1 --source manual --discovered-at 2027-03-01T20:00:00Z "
        "--ra-deg 90 --dec-deg 10",
        "followup create fu-1 --event evt-1 --telescope tel-1 --allocation 1 "
        "--requested-minutes 30 --expires-at 2027-03-05T00:00:00Z",
    ]
    for command in commands:
        assert run_cmd(blank_db, command, actor="requester") == 0, command
    assert (
        run_cmd(blank_db, "followup approve fu-1 --at 2027-03-01T21:00:00Z", actor="approver") == 0
    )
    # Register an operator and a safety officer, then enforce strict mode.
    assert run_cmd(blank_db, "actor create op-actor --name Op --role operator") == 0
    assert run_cmd(blank_db, "actor create safe-actor --name Safe --role safety-officer") == 0
    capsys.readouterr()
    interrupt = [
        "followup",
        "interrupt",
        "fu-1",
        "--run",
        "run-1",
        "--actual-minutes",
        "10",
        "--reason",
        "burst",
        "--at",
        "2027-03-01T20:30:00Z",
    ]
    denied = main(["--db", str(blank_db), "--actor", "op-actor", "--strict-actors", *interrupt])
    assert denied == 1
    assert "permission_denied" in capsys.readouterr().err
    allowed = main(["--db", str(blank_db), "--actor", "safe-actor", "--strict-actors", *interrupt])
    assert allowed == 0
    capsys.readouterr()


def test_migration_13_upgrade_preserves_runs_and_notifications(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "upgrade.db"
    with store_at_schema(path, monkeypatch, 12) as store:
        assert store.schema_version() == 12
        assert "survey_fields" not in table_names(store)
        # Minimal pre-13 data: a notification and the registry chain a
        # run needs is heavy; insert rows directly at the old schema.
        store.conn.execute(
            "INSERT INTO notifications(kind, recipient_email, subject, body, "
            "dedupe_key, created_at, updated_at) VALUES "
            "('run-reminder', 'pi@example.org', 's', 'b', 'k1', "
            "'2027-03-01T00:00:00Z', '2027-03-01T00:00:00Z')"
        )
    with store_at_latest(path, monkeypatch) as store:
        assert store.schema_version() == LATEST_VERSION
        names = table_names(store)
        assert {
            "survey_fields",
            "survey_programs",
            "survey_visits",
            "transient_events",
            "followup_requests",
        } <= names
        # The rebuilt notifications table kept the old row and accepts
        # the new kind; observing_runs gained interruption columns and
        # its status vocabulary now includes interrupted (no CHECK).
        rows = store.query("SELECT kind, dedupe_key FROM notifications")
        assert rows == [{"kind": "run-reminder", "dedupe_key": "k1"}]
        columns = {str(row["name"]) for row in store.query("PRAGMA table_info(observing_runs)")}
        assert {"interrupted_at", "interruption_reason", "interrupted_by_followup_code"} <= columns
        from astrovault.notifications import enqueue_notification

        row = enqueue_notification(
            store,
            actor="ops",
            kind="run-interrupted",
            recipient_email="pi@example.org",
            dedupe_key="run-interrupted:run-1:fu-1",
            values={
                "run_code": "run-1",
                "followup_code": "fu-1",
                "telescope_code": "tel-1",
                "interrupted_at": "2027-03-01T20:30:00Z",
                "event_code": "evt-1",
                "reason": "burst",
                "actual_minutes": 30,
            },
        )
        assert row["kind"] == "run-interrupted" and row["status"] == "pending"


def test_survey_cli_list_filters_and_statuses(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    commands = [
        "survey-field create field-a --name Alpha --ra-deg 10 --dec-deg -20 --radius-arcmin 15",
        "survey-field create field-b --name Beta --ra-deg 20 --dec-deg -25 --radius-arcmin 25",
        "survey create survey-a --field field-a --telescope tel-1 --instrument cam-1 "
        "--cadence-hours 24 --visits-planned 2 --starts-on 2027-03-01 --ends-on 2027-03-05",
        "survey create survey-b --field field-b --telescope tel-1 "
        "--cadence-hours 48 --visits-planned 2 --starts-on 2027-03-01 --ends-on 2027-03-10",
        "survey generate-visits survey-a --starts-at 2027-03-01T20:00:00Z",
        "survey generate-visits survey-b --starts-at 2027-03-02T20:00:00Z",
    ]
    for command in commands:
        assert run_cmd(db, command) == 0, command
    capsys.readouterr()
    code, fields = json_cmd(db, capsys, "survey-field list --status active")
    assert code == 0 and fields["total"] == 2
    assert [row["code"] for row in fields["records"]] == ["field-a", "field-b"]
    code, shown = json_cmd(db, capsys, "survey-field show field-b")
    assert code == 0 and shown["name"] == "Beta" and shown["ra_deg"] == "20"
    assert run_cmd(db, "survey-field status field-b paused") == 0
    capsys.readouterr()
    code, paused = json_cmd(db, capsys, "survey-field list --status paused")
    assert code == 0 and paused["total"] == 1 and paused["records"][0]["code"] == "field-b"
    code, by_field = json_cmd(db, capsys, "survey list --field field-a")
    assert code == 0 and by_field["total"] == 1
    assert by_field["records"][0]["code"] == "survey-a"
    code, by_telescope = json_cmd(db, capsys, "survey list --telescope tel-1")
    assert code == 0 and by_telescope["total"] == 2
    code, by_instrument = json_cmd(db, capsys, "survey list --instrument cam-1")
    assert code == 0 and by_instrument["total"] == 1
    code, program = json_cmd(db, capsys, "survey show survey-b")
    assert code == 0 and program["cadence_hours"] == 48
    assert program["schedule_anchor_at"] == "2027-03-02T20:00:00Z"
    code, visits = json_cmd(db, capsys, "survey visits survey-a --status scheduled")
    assert code == 0 and visits["total"] == 2
    visit_id = visits["records"][0]["id"]
    code, visit = json_cmd(db, capsys, f"survey visit-show {visit_id}")
    assert code == 0 and visit["program_code"] == "survey-a"
    code, missed = json_cmd(db, capsys, f"survey visit-status {visit_id} missed")
    assert code == 0 and missed["status"] == "missed"
    code, missed_list = json_cmd(db, capsys, "survey visits survey-a --status missed")
    assert code == 0 and missed_list["total"] == 1
    code, compliance = json_cmd(
        db, capsys, "survey compliance survey-a --from 2027-03-01 --to 2027-03-01"
    )
    assert code == 1 and compliance["expected_visits"] == 1
    assert compliance["missed_visits"] == 1 and compliance["completed_visits"] == 0


def test_transient_followup_cli_filters_decline_expire(
    db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commands = [
        (
            "transient create evt-a --source supernova --discovered-at 2027-03-01T20:00:00Z "
            "--ra-deg 100 --dec-deg -10 --magnitude 16.5 --uncertainty-arcmin 2.5 "
            "--classification supernova",
            "ops",
        ),
        (
            "transient create evt-b --source asteroid --discovered-at 2027-03-01T21:00:00Z "
            "--ra-microarcsec 360000000000 --dec-microarcsec -36000000000",
            "ops",
        ),
        (
            "followup create fu-a --event evt-a --telescope tel-1 --allocation 1 "
            "--requested-minutes 45 --expires-at 2027-03-04T00:00:00Z",
            "requester-a",
        ),
        (
            "followup create fu-b --event evt-b --telescope tel-1 "
            "--requested-minutes 20 --expires-at 2027-03-02T00:00:00Z",
            "requester-b",
        ),
    ]
    for command, actor in commands:
        assert run_cmd(db, command, actor=actor) == 0, command
    capsys.readouterr()
    code, events = json_cmd(db, capsys, "transient list --source supernova")
    assert code == 0 and events["total"] == 1 and events["records"][0]["code"] == "evt-a"
    code, events = json_cmd(db, capsys, "transient list --classification unclassified")
    assert code == 0 and events["total"] == 1 and events["records"][0]["code"] == "evt-b"
    code, shown = json_cmd(db, capsys, "transient show evt-b --as-of 2027-03-01T22:00:00Z")
    assert code == 0 and shown["ra_deg"] == "100" and shown["dec_deg"] == "-10"
    assert shown["age_minutes"] == 60
    code, score = json_cmd(db, capsys, "transient score evt-a --as-of 2027-03-01T20:00:00Z")
    assert code == 0 and score["magnitude_points"] == 170
    assert score["uncertainty_points"] == 275 and score["priority_score"] == 645
    code, requests = json_cmd(db, capsys, "followup list --event evt-a")
    assert code == 0 and requests["total"] == 1 and requests["records"][0]["code"] == "fu-a"
    code, requests = json_cmd(db, capsys, "followup list --requested-by requester-b")
    assert code == 0 and requests["total"] == 1 and requests["records"][0]["code"] == "fu-b"
    code, declined = json_cmd(
        db,
        capsys,
        "followup decline fu-a --reason too-faint --at 2027-03-01T22:00:00Z",
        actor="approver",
    )
    assert code == 0 and declined["status"] == "declined"
    assert declined["decline_reason"] == "too-faint"
    code, expired = json_cmd(
        db, capsys, "followup list --expired-only --as-of 2027-03-03T00:00:00Z"
    )
    assert code == 0 and expired["total"] == 1 and expired["records"][0]["code"] == "fu-b"
    assert expired["records"][0]["is_expired"] is True
    code, report = json_cmd(db, capsys, "followup report --as-of 2027-03-03T00:00:00Z")
    assert code == 1 and report["expired_pending"] == 1 and report["total_events"] == 2
    code, stored = json_cmd(
        db, capsys, "followup expire fu-b --at 2027-03-03T00:00:00Z", actor="approver"
    )
    assert code == 0 and stored["status"] == "expired" and stored["is_expired"] is False
    code, report = json_cmd(db, capsys, "followup report --as-of 2027-03-03T00:00:00Z")
    assert code == 0 and report["expired_pending"] == 0
    code, shown_request = json_cmd(db, capsys, "followup show fu-a --as-of 2027-03-03T00:00:00Z")
    assert code == 0 and shown_request["status"] == "declined"


def test_metrics_health_survey_state_counts(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    commands = [
        (
            "survey-field create field-live --name Live --ra-deg 30 --dec-deg -40 "
            "--radius-arcmin 20",
            "ops",
        ),
        (
            "survey-field create field-idle --name Idle --ra-deg 40 --dec-deg -35 "
            "--radius-arcmin 20",
            "ops",
        ),
        ("survey-field status field-idle paused", "ops"),
        (
            "survey create survey-live --field field-live --telescope tel-1 "
            "--cadence-hours 24 --visits-planned 3 --starts-on 2027-03-01 "
            "--ends-on 2027-03-10",
            "ops",
        ),
        ("survey status survey-live active", "ops"),
        ("survey generate-visits survey-live --starts-at 2027-03-01T20:00:00Z", "ops"),
        (
            "transient create evt-new --source manual --discovered-at 2027-03-01T20:00:00Z "
            "--ra-deg 30 --dec-deg -40",
            "ops",
        ),
        (
            "transient create evt-closed --source manual --discovered-at 2027-03-01T20:00:00Z "
            "--ra-deg 31 --dec-deg -41",
            "ops",
        ),
        ("transient status evt-closed closed", "ops"),
        (
            "transient create evt-old --source manual --discovered-at 2019-03-01T20:00:00Z "
            "--ra-deg 32 --dec-deg -42",
            "ops",
        ),
        (
            "followup create fu-pending --event evt-new --telescope tel-1 "
            "--requested-minutes 30 --expires-at 2999-03-05T00:00:00Z",
            "requester",
        ),
        (
            "followup create fu-approved --event evt-new --telescope tel-1 "
            "--requested-minutes 30 --expires-at 2999-03-05T00:00:00Z",
            "requester",
        ),
        ("followup approve fu-approved --at 2027-03-01T21:00:00Z", "approver"),
        (
            "followup create fu-stale --event evt-old --telescope tel-1 "
            "--requested-minutes 30 --expires-at 2020-03-05T00:00:00Z",
            "requester",
        ),
    ]
    for command, actor in commands:
        assert run_cmd(db, command, actor=actor) == 0, command
    capsys.readouterr()
    code, metrics = json_cmd(db, capsys, "metrics")
    assert code == 0
    assert metrics["surveys"] == {
        "active_survey_fields": 1,
        "active_survey_programs": 1,
        "scheduled_survey_visits": 3,
        "open_transients": 2,
        "pending_followups": 1,
        "approved_followups": 1,
        "expired_followups": 1,
    }
    assert metrics["by_status"]["survey_field"] == {"active": 1, "paused": 1}
    assert metrics["by_status"]["survey_program"] == {"active": 1}
    assert metrics["by_status"]["transient_event"] == {"closed": 1, "new": 2}
    assert metrics["by_status"]["followup_request"] == {"approved": 1, "requested": 2}
    code, health = json_cmd(db, capsys, "health")
    assert code == 0 and health["surveys"] == metrics["surveys"]
    assert health["counts"]["survey_fields"] == 2
    assert health["counts"]["survey_programs"] == 1
    assert health["counts"]["survey_visits"] == 3
    assert health["counts"]["transient_events"] == 3
    assert health["counts"]["followup_requests"] == 3
