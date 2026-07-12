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
NIGHT_SHIFT = (
    "shift create shift-1 --site cerro-alto --staff op-1 --kind night "
    "--starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-02T04:00:00Z"
)


def ok(db: Path, command: str, actor: str = "ops") -> None:
    assert run_cmd(db, command, actor=actor) == 0, command


def fails(db: Path, command: str, actor: str = "ops") -> None:
    assert run_cmd(db, command, actor=actor) == 1, command


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    path = tmp_path / "n.db"
    for command in SETUP:
        ok(path, command)
    return path


def test_staff_and_certification_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, payload = json_cmd(db, capsys, "staff show op-1")
    assert code == 0 and payload["max_shift_minutes"] == 720
    ok(
        db,
        "staff certify --staff op-1 --certification dome-operations "
        "--issued-on 2027-01-01 --expires-on 2027-12-31",
    )
    code, payload = json_cmd(db, capsys, "staff certifications --staff op-1 --as-of 2028-01-01")
    assert code == 0 and payload["records"][0]["certification_status"] == "expired"
    code, payload = json_cmd(db, capsys, "staff list --role operator")
    assert payload["total"] == 1 and payload["records"][0]["code"] == "op-1"
    ok(db, "staff status op-2 on-leave")
    ok(db, "staff status op-2 active")
    # Duplicate email conflicts (exit 1); a bad role is argparse (exit 2).
    fails(db, "staff create op-9 --name Copy --email op-1@example.org --role operator")
    with pytest.raises(SystemExit) as caught:
        main(
            [
                "--db",
                str(db),
                "--actor",
                "ops",
                "staff",
                "create",
                "op-8",
                "--name",
                "Y",
                "--email",
                "y@example.org",
                "--role",
                "captain",
            ]
        )
    assert caught.value.code == 2


def test_shift_coverage_and_oncall_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ok(db, "shift set-requirement --site cerro-alto --kind night --min-staff 1")
    code, payload = json_cmd(
        db, capsys, "shift coverage --site cerro-alto " "--date 2027-03-01 --kind night"
    )
    assert code == 1 and payload["understaffed"] is True  # partial answer
    ok(db, NIGHT_SHIFT)
    code, payload = json_cmd(db, capsys, "shift coverage --site cerro-alto --date 2027-03-01")
    assert code == 0 and payload["understaffed"] is False
    code, payload = json_cmd(db, capsys, "shift list --staff op-1 --kind night")
    assert payload["total"] == 1 and payload["records"][0]["duration_minutes"] == 480
    fails(
        db,
        "shift create shift-2 --site cerro-alto --staff op-1 --kind day "
        "--starts-at 2027-03-02T00:00:00Z --ends-at 2027-03-02T04:00:00Z",
    )
    ok(
        db,
        "shift create oc-1 --site cerro-alto --staff op-2 --kind on-call "
        "--starts-at 2027-03-01T00:00:00Z --ends-at 2027-03-01T12:00:00Z",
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
        "oncall gaps --site cerro-alto " "--from 2027-03-01T00:00:00Z --to 2027-03-02T00:00:00Z",
    )
    assert code == 1 and payload["gap_minutes"] == 720
    code, payload = json_cmd(db, capsys, "shift requirements --site cerro-alto")
    assert payload["total"] == 1


def test_swap_cli_segregation(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ok(db, NIGHT_SHIFT)
    ok(
        db,
        "swap request swap-1 --shift shift-1 --requested-by op-1 "
        "--replacement op-2 --reason family",
        actor="op-1",
    )
    fails(db, "swap approve swap-1", actor="op-1")  # requester cannot approve
    code, payload = json_cmd(db, capsys, "swap approve swap-1", actor="mgr-1")
    assert code == 0 and payload["status"] == "approved"
    code, payload = json_cmd(db, capsys, "shift show shift-1")
    assert payload["staff_code"] == "op-2"
    code, payload = json_cmd(db, capsys, "swap list --status approved")
    assert payload["total"] == 1


def test_handover_and_nightlog_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ok(
        db,
        "handover create ho-1 --site cerro-alto --outgoing op-1 "
        '--incoming op-2 --summary "Shutter stiff"',
    )
    code, item = json_cmd(
        db, capsys, 'handover add-item ho-1 --text "Laser fault" ' "--severity critical"
    )
    assert code == 0 and item["status"] == "open"
    fails(db, "handover close ho-1")  # unacknowledged critical item
    ok(db, f"handover acknowledge {item['id']} --by op-2", actor="op-2")
    code, payload = json_cmd(db, capsys, "handover items ho-1")
    assert payload["total"] == 1 and payload["records"][0]["acknowledged_by"] == "op-2"
    ok(db, "handover close ho-1")
    code, payload = json_cmd(db, capsys, "handover list --status closed")
    assert payload["total"] == 1 and payload["records"][0]["open_item_count"] == 1

    code, entry = json_cmd(
        db,
        capsys,
        "nightlog add --site cerro-alto --author op-1 "
        '--category observation --text "Opened 20:05" '
        "--date 2027-03-01",
    )
    assert code == 0 and entry["is_correction"] is False
    code, correction = json_cmd(
        db,
        capsys,
        "nightlog add --site cerro-alto --author op-2 "
        '--category weather --text "Correction: 20:15" '
        f"--date 2027-03-01 --corrects {entry['id']}",
    )
    assert correction["is_correction"] is True
    code, payload = json_cmd(db, capsys, "nightlog list --site cerro-alto --date 2027-03-01")
    assert payload["total"] == 2
    code, payload = json_cmd(db, capsys, f"nightlog show {entry['id']}")
    assert payload["corrected_by_entry_ids"] == [correction["id"]]
    # The night log surface has no mutation commands at all.
    parser = build_parser()
    groups = next(a for a in parser._actions if isinstance(getattr(a, "choices", None), dict))
    nightlog_parser = groups.choices["nightlog"]
    sub = next(a for a in nightlog_parser._actions if isinstance(getattr(a, "choices", None), dict))
    assert set(sub.choices) == {"add", "show", "list"}


def test_mutations_require_actor(db: Path) -> None:
    argv = ["--db", str(db), "staff", "status", "op-1", "on-leave"]
    assert main(argv) == 2


def test_cli_declaration_helpers_and_permission_guards() -> None:
    import argparse

    from astrovault import cli_args as ca
    from astrovault import cli_command as cmd
    from astrovault import cli_groups as cg

    assert ca.req("--email").options == {"required": True}
    assert ca.opt("--site", "site_code").dest == "site_code"
    assert ca.choice("--kind", ("night",), required=True).options["choices"] == ("night",)
    assert ca.int_arg("--days", required=True).options["type"] is int
    assert ca.text_arg("--reason", required=True).options == {"required": True}
    assert ca.text_arg("--reason").options == {"default": ""}
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers()
    with pytest.raises(ValueError, match="declares no permission"):
        cg.add_command(subparsers, cmd.Command("x", "x", lambda store: None))
    with pytest.raises(ValueError, match="unknown permission"):
        cg.add_group(subparsers, "g", "g", permission="everything")

    # Partial reports: paged by default, key selects the payload flag
    # whose falsy value makes the answer partial (exit 1).
    paged = cmd.partial_report("load", "load report", lambda store: {"ok": True})
    assert [item.dest for item in paged.args] == ["limit", "offset"]
    assert paged.permission == "read" and paged.kind == "report"
    assert paged.exit_code is not None
    assert paged.exit_code({"ok": True}) == 0
    assert paged.exit_code({"ok": False}) == 1
    ready = cmd.partial_report(
        "readiness", "readiness", lambda store: {"ready": False}, key="ready", paged=False
    )
    assert ready.args == ()
    assert ready.exit_code is not None and ready.exit_code({"ready": False}) == 1
    # Reading pairs: one mutation inheriting the group permission and
    # one paged read whose limit/offset are derived, never passed raw.
    record, listing = cmd.reading_commands(
        record_name="reading",
        record_help="record one reading",
        record_func=lambda store, actor: {"recorded": True},
        record_args=(ca.req("--system", "system_code"),),
        list_name="readings",
        list_help="list readings",
        list_func=lambda store, system_code, limit, offset: ([], 0),
        list_args=(ca.req("--system", "system_code"),),
    )
    assert (record.name, record.mutating, record.permission) == ("reading", True, None)
    assert (listing.name, listing.mutating, listing.permission) == ("readings", False, "read")
    assert [item.dest for item in listing.args] == ["system_code", "limit", "offset"]
    assert listing.omit == ("limit", "offset")
    # Entity specs drive the show/list/status trio and system groups:
    # create first, trio next, subsystem extras last, one permission.
    entity = cg.Entity(
        "widget",
        "widgets",
        lambda store, code: {"code": code},
        lambda store, page: ([], 0),
        ("operational", "decommissioned"),
        lambda store, actor, code, status: {"code": code, "status": status},
        list_extra=(ca.site_arg(required=False),),
    )
    trio = cg.entity_commands(entity)
    assert [command.name for command in trio] == ["show", "list", "status"]
    assert trio[0].help == "show one widget"
    assert trio[1].help == "list widgets"
    assert trio[2].args[1].options["choices"] == ("operational", "decommissioned")
    with pytest.raises(ValueError, match="no create command"):
        cg.system_group(subparsers, "widget", "widgets", entity=entity)
    cg.system_group(
        subparsers,
        "widget",
        "widgets",
        cmd.mutate(
            "create", "create a widget", lambda store, actor, code: {"code": code}, (ca.CODE,)
        ),
        cmd.read_command("summary", "widget summary", lambda store: {"widgets": 0}),
        entity=entity,
        permission="safety",
    )
    widget_parser = subparsers.choices["widget"]
    widget_actions = next(a for a in widget_parser._actions if getattr(a, "choices", None))
    assert list(widget_actions.choices) == ["create", "show", "list", "status", "summary"]
    create_defaults = widget_actions.choices["create"]._defaults
    assert create_defaults["permission"] == "safety"
    assert create_defaults["mutating"] is True
    summary_defaults = widget_actions.choices["summary"]._defaults
    assert summary_defaults["permission"] == "read"
    assert summary_defaults["mutating"] is False

    # Handler mapping: identity dests pass through, fields rename,
    # omit drops a consumed flag, derived computes from the namespace,
    # and mutations receive the actor without declaring it as a flag.
    seen: dict[str, object] = {}

    def capture(store: object, **kwargs: object) -> dict[str, object]:
        seen.update(kwargs)
        return {"accepted": True}

    mapped = cmd.mutate(
        "capture",
        "capture mapped arguments",
        capture,
        (
            ca.CODE,
            ca.opt("--site", "site_code"),
            ca.arg("--mode", default="auto"),
            ca.arg("--scale", type=int, default=2),
        ),
        fields={"widget_code": "code"},
        omit=("mode",),
        derived={"scaled": lambda namespace: namespace.scale * 10},
    )
    namespace = argparse.Namespace(
        code="widget-1", site_code="cerro-alto", mode="manual", scale=3, actor="ops-lead"
    )
    payload, kind = mapped.handler()(None, namespace)  # type: ignore[arg-type]
    assert payload == {"accepted": True}
    assert kind == "row"
    assert seen == {
        "site_code": "cerro-alto",
        "scale": 3,
        "widget_code": "widget-1",
        "scaled": 30,
        "actor": "ops-lead",
    }
    # Raw-result commands return their payload tuple untouched, which
    # export/import style commands use to choose text vs summary.
    raw = cmd.read_command(
        "export",
        "export widgets",
        lambda store: ("widget-1\n", "text", 0),
        raw_result=True,
    )
    assert raw.handler()(None, argparse.Namespace()) == ("widget-1\n", "text", 0)  # type: ignore[arg-type]
    # A read command may not smuggle a mutation permission, and an
    # unknown permission group is refused at declaration time.
    with pytest.raises(ValueError, match="must declare permission='read'"):
        cmd.Command(
            "sneaky",
            "sneaky read",
            lambda store: None,
            mutating=False,
            permission="safety",
        )
    with pytest.raises(ValueError, match="unknown permission group"):
        cmd.Command("odd", "odd command", lambda store: None, permission="everything")

    # Exit helpers are exact inverses over the same payload flag, and
    # page_from_args carries only the four paging/search fields.
    assert cmd.exit_if("understaffed")({"understaffed": True}) == 1
    assert cmd.exit_if("understaffed")({"understaffed": False}) == 0
    assert cmd.exit_unless("covered")({"covered": True}) == 0
    assert cmd.exit_unless("covered")({"covered": False}) == 1
    page = cmd.page_from_args(
        argparse.Namespace(status="operational", search="dome", limit=25, offset=50)
    )
    assert (page.status, page.search, page.limit, page.offset) == (
        "operational",
        "dome",
        25,
        50,
    )

    # Shared code flags always feed the same dests, required or not,
    # so CLI declarations cannot drift from domain parameter names.
    assert ca.site_arg().dest == "site_code"
    assert ca.site_arg(required=False).options["default"] is None
    assert ca.telescope_arg().dest == "telescope_code"
    assert ca.instrument_arg(required=False).dest == "instrument_code"
    assert ca.target_arg().dest == "target_code"
    assert ca.staff_arg().dest == "staff_code"
    assert ca.staff_arg(flag="--assigned-to", dest="assigned_to").dest == "assigned_to"
    assert ca.date_arg().dest == "on_date"
    assert ca.date_arg().options["required"] is True
    assert ca.CODE.dest == "code"
    assert ca.ID.options["type"] is int
    assert ca.NAME.dest == "name"
    assert ca.NOTES.options == {"default": ""}
    assert ca.STARTS_AT.dest == "starts_at"
    assert ca.ENDS_AT.dest == "ends_at"
    assert ca.REASON.dest == "reason"
    assert ca.DESCRIPTION.dest == "description"


def test_staff_reports_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ok(db, NIGHT_SHIFT)
    ok(
        db,
        "staff certify --staff op-1 --certification first-aid "
        "--issued-on 2025-01-01 --expires-on 2027-02-01",
    )
    code, payload = json_cmd(db, capsys, "staff expiring --as-of 2027-03-01 --within-days 30")
    assert code == 1 and payload["expired_count"] == 1  # partial: expired present
    assert payload["rows"][0]["certification"] == "first-aid"
    code, payload = json_cmd(db, capsys, "staff expiring --as-of 2026-01-01 --within-days 30")
    assert code == 0 and payload["total"] == 0
    code, payload = json_cmd(
        db, capsys, "shift workload --from 2027-03-01 --to 2027-03-31 --site cerro-alto"
    )
    assert code == 0 and payload["totals"]["total_minutes"] == 480
    assert payload["rows"][0]["night_minutes"] == 480
    code, payload = json_cmd(
        db,
        capsys,
        "shift check --site cerro-alto --staff op-2 --kind night "
        "--starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-02T04:00:00Z",
    )
    assert code == 0 and payload["ok"] is True
    code, payload = json_cmd(
        db,
        capsys,
        "shift check --site cerro-alto --staff op-1 --kind night "
        "--starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-02T04:00:00Z",
    )
    assert code == 1 and payload["conflict_code"] == "shift_overlap"
    ok(db, "shift set-requirement --site cerro-alto --kind night --min-staff 1")
    code, payload = json_cmd(
        db,
        capsys,
        "shift coverage-range --site cerro-alto --from 2027-03-01 --to 2027-03-03 " "--kind night",
    )
    assert code == 1 and payload["understaffed_days"] == 1
    assert [row["rostered_staff"] for row in payload["rows"]] == [1, 1, 0]


def test_handover_digest_and_nightlog_search_cli(
    db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ok(
        db,
        "handover create ho-1 --site cerro-alto --outgoing op-1 --incoming op-2 "
        '--summary "Shutter stiff"',
    )
    ok(db, 'handover add-item ho-1 --text "Shutter fault" --severity critical')
    code, payload = json_cmd(db, capsys, "handover digest --site cerro-alto")
    assert code == 1 and payload["unacknowledged_critical"] == 1
    code, payload = json_cmd(db, capsys, "handover items ho-1")
    item_id = payload["records"][0]["id"]
    ok(db, f"handover acknowledge {item_id} --by op-2")
    code, payload = json_cmd(db, capsys, "handover digest")
    assert code == 0 and payload["open_handovers"] == 1
    ok(
        db,
        "nightlog add --site cerro-alto --author op-1 --category weather "
        '--text "Seeing 0.8 arcsec" --date 2027-03-01',
    )
    ok(
        db,
        "nightlog add --site cerro-alto --author op-2 --category maintenance "
        '--text "Shutter motor replaced" --date 2027-03-02',
    )
    code, payload = json_cmd(db, capsys, "nightlog list --text-query Seeing")
    assert code == 0 and payload["total"] == 1
    code, payload = json_cmd(db, capsys, "nightlog list --from 2027-03-02 --to 2027-03-02")
    assert payload["total"] == 1 and payload["records"][0]["category"] == "maintenance"


def test_shift_available_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ok(db, NIGHT_SHIFT)
    code, payload = json_cmd(
        db,
        capsys,
        "shift available --site cerro-alto --kind night "
        "--starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-02T04:00:00Z",
    )
    assert code == 0
    assert [row["staff_code"] for row in payload["available"]] == ["mgr-1", "op-2"]
    code, payload = json_cmd(
        db,
        capsys,
        "shift available --site cerro-alto --kind night --role operator "
        "--starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-02T04:00:00Z",
    )
    assert code == 1 and payload["available_count"] == 0


def test_matrix_calendar_brief_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ok(db, NIGHT_SHIFT)
    code, payload = json_cmd(db, capsys, "staff matrix --as-of 2027-03-01")
    assert code == 0 and payload["total"] == 3
    assert payload["rows"][0]["certifications"]["first-aid"]["status"] == "missing"
    code, payload = json_cmd(
        db, capsys, "shift calendar --from 2027-03-01 --to 2027-03-31 --site cerro-alto"
    )
    assert code == 0 and payload["event_count"] == 1
    assert "UID:shift-1@astrovault" in payload["calendar"]
    code, payload = json_cmd(db, capsys, "site brief cerro-alto --date 2027-03-01")
    assert code == 1 and payload["needs_attention"] is True  # nobody on call
    assert payload["site_name"] == "Cerro Alto"


def test_shift_plan_and_apply_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ok(db, "shift set-requirement --site cerro-alto --kind night --min-staff 1")
    code, payload = json_cmd(
        db, capsys, "shift plan --site cerro-alto --from 2027-03-01 --to 2027-03-02 --kind night"
    )
    assert code == 0 and payload["proposal_count"] == 2
    code, payload = json_cmd(
        db,
        capsys,
        "shift apply-plan --site cerro-alto --from 2027-03-01 --to 2027-03-02 --kind night",
    )
    assert code == 0 and payload["created_count"] == 2
    code, payload = json_cmd(db, capsys, "shift list --site cerro-alto")
    assert payload["total"] == 2
