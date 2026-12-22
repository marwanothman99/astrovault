import json
import shlex
import shutil
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from astrovault.cli import main
from astrovault.safety_common import AssetScope
from astrovault.store import Store

ACTOR = "ops-lead"
SITE_CMD = (
    'site create cerro-alto --name "Cerro Alto" --latitude -30.2'
    " --longitude -70.7 --elevation-m 2200"
)
TELESCOPE_CMD = (
    "telescope create tel-1 --site cerro-alto --name Reflector"
    " --aperture-m 2.2 --focal-ratio 8 --mount equatorial"
)


# Session database templates: migrating a fresh database and seeding a
# scenario through dozens of audited transactions costs seconds per test
# (one fsync per commit on this filesystem), while copying the finished
# file costs milliseconds. Each template is built once per session by
# the real seed code, checkpointed, and copied per test; tests still get
# a private, fully independent database file. Migration tests build
# their own databases and never touch templates.
@pytest.fixture(scope="session")
def _db_templates(tmp_path_factory: pytest.TempPathFactory) -> dict[str, tuple[Path, Any]]:
    root = tmp_path_factory.mktemp("db-templates")
    return {"_root": (root, None)}


def _template(templates: dict[str, tuple[Path, Any]], key: str, seed: Any) -> tuple[Path, Any]:
    """The session template for ``key``, built by ``seed(store)`` once."""
    if key not in templates:
        root = templates["_root"][0]
        path = root / f"{key}.db"
        with Store(path) as opened:
            result = seed(opened) if seed is not None else None
            opened.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        templates[key] = (path, result)
    return templates[key]


def _copy_template(
    templates: dict[str, tuple[Path, Any]], key: str, dest: Path, seed: Any = None
) -> Any:
    template, result = _template(templates, key, seed)
    for suffix in ("-wal", "-shm", "-journal"):
        Path(f"{dest}{suffix}").unlink(missing_ok=True)
    shutil.copyfile(template, dest)
    return result


def _reseed(store: Store, templates: dict[str, tuple[Path, Any]], key: str, seed: Any) -> Any:
    """Seed ``store`` from its template, preserving the store object.

    Tests may request ``store`` beside a seeded fixture and expect one
    database, so the template replaces the store's file in place. A
    second seeded fixture on the same store (cycle + people) seeds
    directly instead, since copying would wipe the first scenario.
    """
    if getattr(store, "_template_seeded", None) is not None:
        return seed(store)
    store.close()
    result = _copy_template(templates, key, store.path, seed)
    store.connect()
    store._template_seeded = key  # type: ignore[attr-defined]
    return result


@pytest.fixture()
def store(tmp_path: Path, _db_templates: dict[str, tuple[Path, Any]]) -> Iterator[Store]:
    path = tmp_path / "astrovault.db"
    _copy_template(_db_templates, "empty", path)
    with Store(path) as opened:
        yield opened


@contextmanager
def raises_code(
    error_type: type[Exception], code: str, exit_code: int | None = None
) -> Iterator[Any]:
    """Assert a typed error with exactly this stable code is raised."""
    with pytest.raises(error_type) as caught:
        yield caught
    assert caught.value.code == code  # type: ignore[attr-defined]
    if exit_code is not None:
        assert caught.value.exit_code == exit_code  # type: ignore[attr-defined]


def call_with(store: Store, func: Any, defaults: dict[str, Any], overrides: dict[str, Any]) -> Any:
    """Call a domain creator with factory defaults plus test overrides.

    The shared test actor is supplied unless defaults or overrides name
    another, so factory shapes state only what they vary. ``factory``
    binds this shape to one creator and its defaults at module level.
    """
    return func(store, **{"actor": ACTOR, **defaults, **overrides})


def factory(func: Any, defaults: dict[str, Any]) -> Any:
    """Bind a domain creator to its test defaults as a ``make_*`` helper.

    The returned helper takes the store, an optional positional code
    replacing the default ``code``, and keyword overrides; the shared
    test actor rides along through :func:`call_with`. Declaring the
    defaults once at module level keeps each entity's factory shape
    stated in one place instead of restating the same wrapper body.

    A positional code replaces the default code, keyword overrides
    replace any other default, and an explicit ``actor`` override
    still wins over the shared test actor. Helpers whose defaults
    depend on the code (a subject's image path, for example) keep
    their hand-written wrapper; everything else states only the
    creator and its defaults.
    """

    def make(store: Store, code: str | None = None, **overrides: Any) -> Any:
        if code is not None:
            overrides = {"code": code, **overrides}
        return call_with(store, func, defaults, overrides)

    return make


@pytest.fixture()
def assets(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """A store seeded with site/telescope/instrument/investigators."""
    from tests.test_maintenance import seed_assets

    _reseed(store, _db_templates, "assets", seed_assets)
    return store


@pytest.fixture()
def grant_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """A store seeded with grant-1, its budget lines, and source."""
    from tests.test_grants import seed_grant

    _reseed(store, _db_templates, "grant", seed_grant)
    return store


@contextmanager
def store_at_schema(path: Path, monkeypatch: Any, version: int) -> Iterator[Store]:
    """Open a store with migrations truncated to ``version`` (upgrade tests)."""
    import astrovault.store as store_module
    from astrovault.schema import MIGRATIONS

    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS[:version])
    monkeypatch.setattr(store_module, "LATEST_VERSION", version)
    with Store(path) as opened:
        yield opened


@contextmanager
def store_at_latest(path: Path, monkeypatch: Any) -> Iterator[Store]:
    """Reopen a store with the full migration set after a truncated open."""
    import astrovault.store as store_module
    from astrovault.schema import LATEST_VERSION, MIGRATIONS

    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS)
    monkeypatch.setattr(store_module, "LATEST_VERSION", LATEST_VERSION)
    with Store(path) as opened:
        yield opened


def table_names(store: Store) -> set[str]:
    """All table names in the database, for migration assertions."""
    return {
        str(row["name"])
        for row in store.query("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def _split(command: str) -> list[str]:
    _cmd = command.replace("\\", "/") if sys.platform == "win32" else command
    return shlex.split(_cmd)


def run_cmd(
    db: Path, command: str, *, actor: str = "ops", capsys: pytest.CaptureFixture[str] | None = None
) -> int:
    """Run one CLI command line (shlex-split) against ``db`` as ``actor``.

    With ``capsys`` given, captured output is drained afterwards, for
    commands whose output the test does not inspect.
    """
    code = main(["--db", str(db), "--actor", actor, *_split(command)])
    if capsys is not None:
        capsys.readouterr()
    return code


def run_strict(db: Path, command: str, *, actor: str) -> int:
    """Run one CLI command line in strict-actor mode as ``actor``."""
    return main(["--db", str(db), "--actor", actor, "--strict-actors", *_split(command)])


def run_parse(
    db: Path, capsys: pytest.CaptureFixture[str], command: str, actor: str = "ops"
) -> tuple[int, Any]:
    """Run one CLI command whose stdout is JSON; return (exit code, payload).

    For commands that print a JSON report without ``--json`` (export,
    import, backup), so tests do not restate the drain-and-parse pair.
    """
    capsys.readouterr()
    code = run_cmd(db, command, actor=actor)
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else {}


def run_json(db: Path, capsys: pytest.CaptureFixture[str], command: str) -> Any:
    """Run a read command with --json and return the parsed payload."""
    capsys.readouterr()
    assert main(["--db", str(db), "--json", *_split(command)]) == 0
    return json.loads(capsys.readouterr().out)


def json_cmd(
    db: Path, capsys: pytest.CaptureFixture[str], command: str, actor: str = "ops"
) -> tuple[int, Any]:
    """Run one CLI command with --json; return (exit code, parsed payload)."""
    capsys.readouterr()
    code = main(["--db", str(db), "--actor", actor, "--json", *_split(command)])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else {}


# One CLI seed for a working network: site/telescope/instrument, people,
# an accepted proposal with an allocation, a target, and run-1 with the
# target planned. Shared so CLI tests do not each restate the setup.
NETWORK_COMMANDS = (
    SITE_CMD,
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
    "target create m31 --name Andromeda --object-type galaxy --ra 00:42:44.3 --dec=+41:16:09",
    "run create run-1 --allocation 1 --telescope tel-1 --instrument cam-1 "
    "--observer pi-1 --starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-01T23:00:00Z",
    "run add-target run-1 --target m31 --sequence 1 --planned-minutes 90 --priority high",
)


def seed_network_cli(db: Path, capsys: pytest.CaptureFixture[str] | None = None) -> None:
    for command in NETWORK_COMMANDS:
        assert run_cmd(db, command) == 0, command
    if capsys is not None:
        capsys.readouterr()


@pytest.fixture()
def blank_db(tmp_path: Path, _db_templates: dict[str, tuple[Path, Any]]) -> Path:
    """An unseeded (migrated, empty) database for CLI tests."""
    path = tmp_path / "n.db"
    _copy_template(_db_templates, "empty", path)
    return path


@pytest.fixture()
def db(blank_db: Path, _db_templates: dict[str, tuple[Path, Any]]) -> Path:
    """A database seeded through the CLI with the shared network setup.

    The template is built once by running NETWORK_COMMANDS through the
    real CLI; each test copies the finished file.
    """

    def build(store: Store) -> None:
        store.close()
        seed_network_cli(store.path)
        store.connect()

    _copy_template(_db_templates, "network-cli", blank_db, build)
    return blank_db


def with_scope_override(
    kwargs: dict[str, object], overrides: dict[str, object]
) -> dict[str, object]:
    """Apply scope_type/scope_code test overrides as one AssetScope kwarg."""
    scope_type = overrides.pop("scope_type", None)
    scope_code = overrides.pop("scope_code", None)
    if scope_type is not None:
        kwargs["scope"] = AssetScope(str(scope_type), str(scope_code))
    kwargs.update(overrides)
    return kwargs


def call_scoped(
    store: Store, func: Any, defaults: dict[str, Any], overrides: dict[str, Any]
) -> Any:
    """``call_with`` for scoped creators (scope_type/scope_code overrides)."""
    return call_with(store, func, defaults, with_scope_override({}, dict(overrides)))


# Shared record factories: one home for the default site/telescope/people/
# target shapes every seed helper used to restate. Overrides pass through
# to the domain creator, so a test states only what it varies.
def _factory(creator: Any, defaults: dict[str, Any]) -> Any:
    def make(store: Store, code: str | None = None, **overrides: Any) -> Any:
        kwargs = {**defaults, **overrides}
        if code is not None:
            kwargs["code"] = code
            if "email" in defaults and "email" not in overrides:
                kwargs["email"] = f"{code}@example.org"
        return creator(store, actor=ACTOR, **kwargs)

    return make


def _make_factories() -> tuple[Any, ...]:
    from astrovault import (
        archive,
        calibration_plans,
        conditions,
        cycles,
        exposures,
        instrument_configs,
        instruments,
        people,
        pipeline_jobs,
        proposals,
        shifts,
        sites,
        staff,
        targets,
        telescopes,
    )

    return (
        _factory(
            sites.create_site,
            {
                "code": "cerro-alto",
                "name": "Cerro Alto",
                "latitude_deg": -30.2,
                "longitude_deg": -70.7,
                "elevation_m": 2200.0,
            },
        ),
        _factory(
            telescopes.create_telescope,
            {
                "code": "tel-1",
                "site_code": "cerro-alto",
                "name": "Reflector One",
                "aperture_m": 2.2,
                "focal_ratio": 8.0,
                "mount_type": "equatorial",
            },
        ),
        _factory(
            instruments.create_instrument, {"code": "cam-1", "name": "Camera", "kind": "imager"}
        ),
        _factory(people.create_institution, {"code": "astro-inst", "name": "Astronomy Institute"}),
        _factory(
            people.create_investigator,
            {
                "code": "pi-1",
                "institution_code": "astro-inst",
                "full_name": "Pat Investigator",
                "email": "pi-1@example.org",
                "role": "principal-investigator",
            },
        ),
        _factory(
            staff.create_staff_member,
            {
                "code": "op-1",
                "full_name": "Olive Operator",
                "email": "op-1@example.org",
                "staff_role": "operator",
            },
        ),
        _factory(
            shifts.create_shift,
            {
                "code": "shift-1",
                "site_code": "cerro-alto",
                "staff_code": "op-1",
                "shift_kind": "night",
                "starts_at": "2027-03-01T20:00:00Z",
                "ends_at": "2027-03-02T04:00:00Z",
            },
        ),
        _factory(
            targets.create_target,
            {
                "code": "m31",
                "name": "Andromeda Galaxy",
                "object_type": "galaxy",
                "ra_sexagesimal": "00:42:44.3",
                "dec_sexagesimal": "+41:16:09",
                "magnitude": 3.4,
                "catalogue": "Messier",
            },
        ),
        _factory(
            instrument_configs.create_config,
            {
                "code": "cfg-1",
                "instrument_code": "cam-1",
                "name": "deep-imaging",
                "kind": "imaging",
                "filter_name": "V",
                "readout_mode": "slow",
                "binning_x": 2,
                "binning_y": 2,
                "gain": "1.25",
                "default_exposure_seconds": 600,
            },
        ),
        _factory(
            pipeline_jobs.create_job,
            {
                "code": "job-1",
                "pipeline_name": "reduce",
                "pipeline_version": "2.0",
                "product_code": "raw-1",
                "queued_at": "2027-03-02T00:00:00Z",
            },
        ),
        _factory(
            archive.create_archive_location,
            {
                "code": "tape-1",
                "name": "Tape Library One",
                "medium": "tape",
                "capacity_bytes": 3_000_000,
            },
        ),
        _factory(
            calibration_plans.create_calibration_plan,
            {
                "code": "flat-nightly",
                "instrument_code": "cam-1",
                "kind": "flat",
                "cadence": "nightly",
                "required_count": 10,
                "exposure_seconds": "2.5",
            },
        ),
        _factory(
            conditions.record_reading,
            {
                "site_code": "cerro-alto",
                "recorded_at": "2027-03-01T20:00:00Z",
                "temperature_c": "8.5",
                "humidity_percent": 40,
                "wind_speed_ms": "6.2",
                "wind_direction_deg": 270,
                "pressure_hpa": "780.4",
            },
        ),
        _factory(
            proposals.create_proposal,
            {
                "code": "prop-1",
                "cycle_code": "cycle-2027a",
                "pi_code": "pi-1",
                "title": "Transits",
                "abstract": "We observe.",
                "science_category": "exoplanets",
                "requested_hours": "40",
            },
        ),
        _factory(
            cycles.create_cycle,
            {
                "code": "cycle-2027b",
                "name": "2027B",
                "starts_on": "2027-08-01",
                "ends_on": "2028-01-31",
                "min_reviews": 1,
                "max_requested_hours": "100",
            },
        ),
        _factory(
            exposures.create_exposure,
            {
                "run_code": "run-1",
                "target_code": "m31",
                "instrument_code": "cam-1",
                "started_at": "2027-03-01T20:05:00Z",
                "duration_seconds": 600,
                "filter_name": "V",
            },
        ),
    )


(
    make_site,
    make_telescope,
    make_instrument,
    make_institution,
    make_investigator,
    make_staff,
    make_shift,
    make_target,
    make_config,
    make_job,
    make_location,
    make_plan,
    make_reading,
    make_proposal,
    make_cycle,
    make_exposure,
) = _make_factories()


def make_north_target(store: Store) -> Any:
    """A far-northern target that never clears southern-site limits."""
    return make_target(
        store,
        "north-1",
        name="North",
        object_type="star",
        ra_deg=10.0,
        dec_deg=85.0,
        ra_sexagesimal=None,
        dec_sexagesimal=None,
    )


@pytest.fixture()
def report_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """The hand-computed reporting scenario (tests/report_seed.py)."""
    from tests.report_seed import seed_report_scenario

    _reseed(store, _db_templates, "report", seed_report_scenario)
    return store


@pytest.fixture()
def roster(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """Site cerro-alto with op-1 (operator) and op-2 (engineer) on staff."""

    def seed(opened: Store) -> None:
        make_site(opened)
        make_staff(opened)
        make_staff(opened, "op-2", staff_role="engineer")

    _reseed(store, _db_templates, "roster", seed)
    return store


@pytest.fixture()
def tac_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """TAC seeded: panel, proposals, and reviewers (tests.test_tac_panels)."""
    from tests.test_tac_panels import seed_tac

    _reseed(store, _db_templates, "tac", seed_tac)
    return store


@pytest.fixture()
def agreement_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """Institution astro-inst with active agree-1 guaranteeing 900."""
    from tests.test_agreements import seed_agreement

    _reseed(store, _db_templates, "agreement", seed_agreement)
    return store


@pytest.fixture()
def network_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """Network seeded: tel-1/cam-1, PI pi-1, 600 awarded minutes."""
    from tests.test_runs import seed_network

    _reseed(store, _db_templates, "network", seed_network)
    return store


@pytest.fixture()
def allocation_id(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> int:
    """Accepted proposal, tel-1/cam-1, one awarded allocation (10 hours)."""
    from tests.test_runs import seed_network

    result = _reseed(store, _db_templates, "network", seed_network)
    return int(result)


@pytest.fixture()
def run_with_target(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """run-1 booked on tel-1/cam-1 with m31 planned (tests/test_exposures.py)."""
    from tests.test_exposures import seed_run_with_target

    _reseed(store, _db_templates, "run-target", seed_run_with_target)
    return store


@pytest.fixture()
def rich_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """The rich portability scenario (tests/test_portability.py seed_rich)."""
    from tests.test_portability import seed_rich

    _reseed(store, _db_templates, "rich", seed_rich)
    return store


@pytest.fixture()
def people_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """Institution and investigators seeded (tests/test_proposals.py)."""
    from tests.test_proposals import seed_people

    _reseed(store, _db_templates, "people", seed_people)
    return store


@pytest.fixture()
def telescope_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """Site and telescope seeded (tests/test_registry.py)."""
    from tests.test_registry import seed_telescope

    _reseed(store, _db_templates, "telescope", seed_telescope)
    return store


@pytest.fixture()
def cycle_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """People and an open proposal cycle seeded (tests/test_proposals.py)."""
    from tests.test_proposals import seed_cycle

    _reseed(store, _db_templates, "cycle", seed_cycle)
    return store


@pytest.fixture()
def site_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """Site, telescope, and unmounted instrument seeded for facilities."""
    from tests.test_facilities import seed_site

    _reseed(store, _db_templates, "facility", seed_site)
    return store


@pytest.fixture()
def candidate_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """Cerro Alto with candidate hd1-b seeded (tests/exoplanet_seed.py)."""
    from tests.exoplanet_seed import seed_candidate

    _reseed(store, _db_templates, "exoplanet", seed_candidate)
    return store


@pytest.fixture()
def spectroscopy_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """Spectrographs spec-1/spec-2, camera, targets (tests/spectroscopy_seed.py)."""
    from tests.spectroscopy_seed import seed_spectroscopy

    _reseed(store, _db_templates, "spectroscopy", seed_spectroscopy)
    return store


@pytest.fixture()
def photometry_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """Imagers, spectrograph, variable/comp/standard targets (photometry_seed)."""
    from tests.photometry_seed import seed_photometry

    _reseed(store, _db_templates, "photometry", seed_photometry)
    return store


@pytest.fixture()
def astrometry_store(store: Store, _db_templates: dict[str, tuple[Path, Any]]) -> Store:
    """Imagers, spectrograph, position targets (tests/astrometry_seed.py)."""
    from tests.astrometry_seed import seed_astrometry

    _reseed(store, _db_templates, "astrometry", seed_astrometry)
    return store


@pytest.fixture()
def radio_store(store: Store) -> Store:
    """A store with site cerro-alto seeded for radio tests."""
    make_site(store)
    return store
