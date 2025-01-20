"""Audit trail outcomes for survey, transient, and follow-up mutations."""

from pathlib import Path

import pytest

from tests.conftest import json_cmd, run_cmd


def audit_rows(db: Path, capsys: pytest.CaptureFixture[str], query: str) -> list[dict]:
    code, payload = json_cmd(db, capsys, f"audit list {query}")
    assert code == 0, query
    return payload["records"]


def test_survey_audit_trail_records_each_mutation(
    db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commands = [
        "survey-field create field-audit --name Audited --ra-deg 123.5 --dec-deg -12.25 "
        "--radius-arcmin 42.5 --priority 1",
        "survey create survey-audit --field field-audit --telescope tel-1 "
        "--instrument cam-1 --cadence-hours 12 --visits-planned 4 "
        "--visit-minutes 45 --starts-on 2027-03-01 --ends-on 2027-03-10",
        "survey status survey-audit active",
        "survey generate-visits survey-audit --starts-at 2027-03-01T20:00:00Z",
        "survey-field status field-audit paused",
        "survey-field status field-audit active",
    ]
    for command in commands:
        assert run_cmd(db, command, actor="survey-lead") == 0, command
    capsys.readouterr()
    code, visits = json_cmd(db, capsys, "survey visits survey-audit")
    assert code == 0 and visits["total"] == 4
    visit_id = visits["records"][0]["id"]
    assert (
        run_cmd(
            db,
            f"survey visit-status {visit_id} weather-lost " "--actual-at 2027-03-01T20:10:00Z",
            actor="night-operator",
        )
        == 0
    )
    capsys.readouterr()

    field_rows = audit_rows(db, capsys, "--entity survey_field --entity-id field-audit")
    assert [row["action"] for row in field_rows] == [
        "survey_field.status",
        "survey_field.status",
        "survey_field.create",
    ]
    assert field_rows[0]["actor"] == "survey-lead"
    assert field_rows[0]["detail"] == {"from": "paused", "to": "active"}
    assert field_rows[1]["detail"] == {"from": "active", "to": "paused"}
    assert field_rows[2]["entity"] == "survey_field"
    assert field_rows[2]["entity_id"] == "field-audit"

    program_rows = audit_rows(db, capsys, "--entity survey_program --entity-id survey-audit")
    assert [row["action"] for row in program_rows] == [
        "survey_program.generate_visits",
        "survey_program.status",
        "survey_program.create",
    ]
    generation = program_rows[0]["detail"]
    assert generation["starts_at"] == "2027-03-01T20:00:00Z"
    assert generation["requested"] == 4
    assert generation["created"] == 4
    assert generation["skipped_existing"] == 0
    assert generation["conflicts"] == 0
    assert program_rows[1]["detail"] == {"from": "draft", "to": "active"}

    visit_rows = audit_rows(db, capsys, f"--entity survey_visit --entity-id {visit_id}")
    assert len(visit_rows) == 1
    assert visit_rows[0]["action"] == "survey_visit.status"
    assert visit_rows[0]["actor"] == "night-operator"
    assert visit_rows[0]["detail"]["program"] == "survey-audit"
    assert visit_rows[0]["detail"]["from"] == "scheduled"
    assert visit_rows[0]["detail"]["to"] == "weather-lost"
    assert visit_rows[0]["detail"]["actual_at"] == "2027-03-01T20:10:00Z"
    assert visit_rows[0]["detail"]["run"] is None

    actor_rows = audit_rows(db, capsys, "--actor-filter survey-lead")
    survey_actions = [row["action"] for row in actor_rows if row["entity"].startswith("survey_")]
    assert survey_actions == [
        "survey_field.status",
        "survey_field.status",
        "survey_program.generate_visits",
        "survey_program.status",
        "survey_program.create",
        "survey_field.create",
    ]


def test_transient_followup_audit_trail(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    commands = [
        (
            "transient create evt-audit --source neutrino "
            "--discovered-at 2027-03-01T20:00:00Z --ra-deg 88.25 --dec-deg 14.5 "
            "--magnitude 17.25 --uncertainty-arcmin 3.5",
            "alert-operator",
        ),
        ("transient status evt-audit triaged", "triage-lead"),
        ("transient classify evt-audit kilonova", "triage-lead"),
        (
            "followup create fu-audit --event evt-audit --telescope tel-1 "
            "--instrument cam-1 --allocation 1 --requested-minutes 50 "
            "--expires-at 2027-03-04T00:00:00Z",
            "requester-audit",
        ),
        ("followup approve fu-audit --at 2027-03-01T20:20:00Z", "approver-audit"),
        (
            "followup interrupt fu-audit --run run-1 --actual-minutes 25 "
            "--reason neutrino-alert --at 2027-03-01T20:25:00Z",
            "safety-audit",
        ),
        (
            "followup schedule fu-audit --run run-audit-fu "
            "--starts-at 2027-03-01T20:30:00Z --observer pi-1",
            "scheduler-audit",
        ),
        ("followup complete fu-audit --completed-at 2027-03-01T21:20:00Z", "scheduler-audit"),
        ("transient status evt-audit closed", "triage-lead"),
    ]
    for command, actor in commands:
        assert run_cmd(db, command, actor=actor) == 0, command
    capsys.readouterr()

    event_rows = audit_rows(db, capsys, "--entity transient_event --entity-id evt-audit")
    assert [row["action"] for row in event_rows] == [
        "transient_event.status",
        "transient_event.classify",
        "transient_event.status",
        "transient_event.create",
    ]
    assert event_rows[0]["detail"] == {"from": "following", "to": "closed"}
    assert event_rows[1]["detail"] == {"from": "unclassified", "to": "kilonova"}
    assert event_rows[2]["detail"] == {"from": "new", "to": "triaged"}
    assert event_rows[3]["actor"] == "alert-operator"

    request_rows = audit_rows(db, capsys, "--entity followup_request --entity-id fu-audit")
    assert [row["action"] for row in request_rows] == [
        "followup_request.completed",
        "followup_request.scheduled",
        "followup_request.approved",
        "followup_request.create",
    ]
    assert request_rows[0]["detail"] == {
        "run": "run-audit-fu",
        "completed_at": "2027-03-01T21:20:00Z",
    }
    assert request_rows[1]["detail"]["run"] == "run-audit-fu"
    assert request_rows[1]["detail"]["allocation"] == 1
    assert request_rows[1]["detail"]["starts_at"] == "2027-03-01T20:30:00Z"
    assert request_rows[1]["detail"]["ends_at"] == "2027-03-01T21:20:00Z"
    assert request_rows[1]["detail"]["event"] == "evt-audit"
    assert request_rows[2]["actor"] == "approver-audit"
    assert request_rows[2]["detail"]["requested_by"] == "requester-audit"
    assert request_rows[2]["detail"]["decided_at"] == "2027-03-01T20:20:00Z"
    assert request_rows[3]["actor"] == "requester-audit"

    run_rows = audit_rows(db, capsys, "--entity run --entity-id run-1")
    interrupted = [row for row in run_rows if row["action"] == "run.interrupted"]
    assert len(interrupted) == 1
    assert interrupted[0]["actor"] == "safety-audit"
    assert interrupted[0]["detail"]["followup"] == "fu-audit"
    assert interrupted[0]["detail"]["event"] == "evt-audit"
    assert interrupted[0]["detail"]["reason"] == "neutrino-alert"
    assert interrupted[0]["detail"]["actual_minutes"] == 25
    assert interrupted[0]["detail"]["interrupted_at"] == "2027-03-01T20:25:00Z"
    assert interrupted[0]["detail"]["notification_status"] == "pending"
    assert isinstance(interrupted[0]["detail"]["notification_id"], int)

    approver_rows = audit_rows(db, capsys, "--actor-filter approver-audit")
    assert [row["action"] for row in approver_rows] == ["followup_request.approved"]
    scheduler_rows = audit_rows(db, capsys, "--actor-filter scheduler-audit")
    assert [row["action"] for row in scheduler_rows] == [
        "followup_request.completed",
        "followup_request.scheduled",
        "run.create",
    ]
    assert scheduler_rows[2]["entity"] == "run"
    assert scheduler_rows[2]["entity_id"] == "run-audit-fu"


def test_declined_and_expired_followup_audit_details(
    db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commands = [
        (
            "transient create evt-audit-old --source manual "
            "--discovered-at 2019-03-01T20:00:00Z --ra-deg 10 --dec-deg -5",
            "alert-operator",
        ),
        (
            "followup create fu-declined-audit --event evt-audit-old --telescope tel-1 "
            "--requested-minutes 15 --expires-at 2027-03-04T00:00:00Z",
            "requester-audit",
        ),
        (
            "followup decline fu-declined-audit --reason below-horizon "
            "--at 2027-03-01T21:00:00Z",
            "approver-audit",
        ),
        (
            "followup create fu-expired-audit --event evt-audit-old --telescope tel-1 "
            "--requested-minutes 15 --expires-at 2020-03-04T00:00:00Z",
            "requester-audit",
        ),
        ("followup expire fu-expired-audit --at 2020-03-05T00:00:00Z", "approver-audit"),
    ]
    for command, actor in commands:
        assert run_cmd(db, command, actor=actor) == 0, command
    capsys.readouterr()
    declined_rows = audit_rows(
        db, capsys, "--entity followup_request --entity-id fu-declined-audit"
    )
    assert [row["action"] for row in declined_rows] == [
        "followup_request.declined",
        "followup_request.create",
    ]
    assert declined_rows[0]["detail"]["reason"] == "below-horizon"
    assert declined_rows[0]["detail"]["requested_by"] == "requester-audit"
    assert declined_rows[0]["detail"]["decided_at"] == "2027-03-01T21:00:00Z"
    expired_rows = audit_rows(db, capsys, "--entity followup_request --entity-id fu-expired-audit")
    assert [row["action"] for row in expired_rows] == [
        "followup_request.expired",
        "followup_request.create",
    ]
    assert expired_rows[0]["detail"] == {
        "from": "requested",
        "expires_at": "2020-03-04T00:00:00Z",
    }
