import json
from pathlib import Path

import pytest

from astrovault.cli import main
from astrovault.errors import NotFoundError, ValidationError
from astrovault.run_lifecycle import complete_run, start_run, weather_lost_run
from astrovault.run_targets import add_run_target, mark_run_target
from astrovault.schedule import night_schedule
from astrovault.store import Store
from tests.conftest import ACTOR, run_cmd
from tests.test_runs import NIGHT, book, seed_network, seed_second_telescope
from tests.test_targets import seed_target


def test_night_schedule_totals(store: Store) -> None:
    allocation_id = seed_network(store, hours="20")
    allocation_two = seed_second_telescope(store)
    seed_target(store, "m31")
    seed_target(store, "m42", name="Orion Nebula", object_type="nebula")
    book(store, allocation_id)  # run-1 tel-1 20:00-23:00, will complete
    add_run_target(
        store, actor=ACTOR, run_code="run-1", target_code="m31", sequence=1, planned_minutes=60
    )
    add_run_target(
        store, actor=ACTOR, run_code="run-1", target_code="m42", sequence=2, planned_minutes=60
    )
    start_run(store, actor=ACTOR, code="run-1")
    mark_run_target(store, actor=ACTOR, run_code="run-1", target_code="m31", status="observed")
    mark_run_target(store, actor=ACTOR, run_code="run-1", target_code="m42", status="skipped")
    complete_run(store, actor=ACTOR, code="run-1", actual_minutes=150)
    book(
        store,
        allocation_two,
        code="run-2",
        telescope_code="tel-2",
        instrument_code=None,
        observer_code="co-1",
        starts_at=f"{NIGHT}T21:00:00Z",
        ends_at=f"{NIGHT}T22:30:00Z",
    )
    book(
        store,
        allocation_id,
        code="run-3",
        instrument_code=None,
        observer_code="rev-1",
        starts_at=f"{NIGHT}T23:30:00Z",
        ends_at="2027-03-02T00:30:00Z",
    )  # crosses midnight, counts on start date
    weather_lost_run(store, actor=ACTOR, code="run-3")
    report = night_schedule(store, site_code="cerro-alto", on_date=NIGHT)
    assert [row["code"] for row in report["runs"]] == ["run-1", "run-2", "run-3"]  # type: ignore[union-attr]
    totals = report["totals"]
    assert isinstance(totals, dict)
    assert totals["run_count"] == 3
    assert totals["scheduled_minutes"] == 90  # only run-2 still to come
    assert totals["completed_minutes"] == 150  # actual, not the 180 window
    assert totals["weather_lost_runs"] == 1
    assert totals["cancelled_runs"] == 0
    assert totals["targets_total"] == 2
    assert totals["targets_observed"] == 1
    assert totals["targets_skipped"] == 1
    assert totals["targets_planned"] == 0
    empty = night_schedule(store, site_code="cerro-alto", on_date="2027-03-05")
    assert empty["runs"] == []
    assert isinstance(empty["totals"], dict) and empty["totals"]["run_count"] == 0
    with pytest.raises(NotFoundError):
        night_schedule(store, site_code="nowhere", on_date=NIGHT)
    with pytest.raises(ValidationError):
        night_schedule(store, site_code="cerro-alto", on_date="01/03/2027")


def test_run_cli_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    commands = [
        'site create cerro-alto --name "Cerro Alto" --latitude -30.2 '
        "--longitude -70.7 --elevation-m 2200",
        "telescope create tel-1 --site cerro-alto --name Reflector --aperture-m 2.2 "
        "--focal-ratio 8 --mount equatorial --hourly-rate 120.00",
        "instrument create cam-1 --name Camera --kind imager",
        "instrument mount cam-1 --telescope tel-1",
        "institution create astro-inst --name Institute",
        "investigator create pi-1 --institution astro-inst --name Pat "
        "--email pat@example.org --role principal-investigator",
        "investigator create rev-1 --institution astro-inst --name Rue "
        "--email rue@example.org --role observer",
        "cycle create cycle-2027a --name 2027A --starts-on 2027-02-01 "
        "--ends-on 2027-07-31 --min-reviews 1 --max-requested-hours 100",
        "cycle status cycle-2027a open",
        "proposal create prop-1 --cycle cycle-2027a --pi pi-1 --title Transits "
        "--abstract We-observe --science-category exoplanets --requested-hours 40",
        "proposal submit prop-1",
        "cycle status cycle-2027a review",
        "review add --proposal prop-1 --reviewer rev-1 --score 9 --recommendation accept",
        "proposal decide prop-1 accepted",
        "allocation award --proposal prop-1 --telescope tel-1 --hours 10",
        "target create m31 --name Andromeda --object-type galaxy "
        "--ra 00:42:44.3 --dec=+41:16:09",
        "run create run-1 --allocation 1 --telescope tel-1 --instrument cam-1 "
        "--observer pi-1 --starts-at 2027-03-01T20:00:00Z "
        "--ends-at 2027-03-01T23:00:00Z",
        "run add-target run-1 --target m31 --sequence 1 --planned-minutes 90 " "--priority high",
    ]
    for command in commands:
        assert run_cmd(db, command) == 0, command
    capsys.readouterr()
    # Allocation and run price their minutes at the telescope rate.
    assert main(["--db", str(db), "--json", "allocation", "list"]) == 0
    allocation = json.loads(capsys.readouterr().out)["records"][0]
    assert allocation["allocated_minutes"] == 600
    assert allocation["estimated_cost"] == "1200.00"
    assert main(["--db", str(db), "--json", "run", "show", "run-1"]) == 0
    run = json.loads(capsys.readouterr().out)
    assert run["duration_minutes"] == 180
    assert run["estimated_cost_cents"] == 36000
    assert run["target_count"] == 1
    assert (
        main(
            [
                "--db",
                str(db),
                "--json",
                "run",
                "schedule",
                "--site",
                "cerro-alto",
                "--date",
                "2027-03-01",
            ]
        )
        == 0
    )
    schedule = json.loads(capsys.readouterr().out)
    assert schedule["totals"]["scheduled_minutes"] == 180
    assert schedule["totals"]["targets_planned"] == 1
    # Overlapping rebooking conflicts (exit 1); fractional minutes refused (2).
    clash = (
        "run create run-2 --allocation 1 --telescope tel-1 --observer pi-1 "
        "--starts-at 2027-03-01T22:00:00Z --ends-at 2027-03-02T01:00:00Z"
    )
    assert run_cmd(db, clash) == 1
    assert "telescope_overlap" in capsys.readouterr().err
    assert run_cmd(db, "allocation award --proposal prop-1 --telescope tel-1 " "--hours 0.01") == 2
    capsys.readouterr()
    for command in (
        "run start run-1",
        "run mark-target run-1 --target m31 observed",
        "run complete run-1 --actual-minutes 150",
        "run list-targets run-1",
        "run list --status completed",
    ):
        assert run_cmd(db, command) == 0, command
    out = capsys.readouterr().out
    assert "observed" in out and "run-1" in out
    assert main(["--db", str(db), "--json", "health"]) == 0
    health = json.loads(capsys.readouterr().out)
    assert health["counts"]["runs"] == 1
    assert health["counts"]["targets"] == 1
    assert health["checks"]["integrity_check"] == "ok"
