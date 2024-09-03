import json
import shlex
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


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    with Store(tmp_path / "astrovault.db") as opened:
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
    """Call a domain creator with factory defaults plus test overrides."""
    return func(store, **{**defaults, **overrides})


@pytest.fixture()
def assets(store: Store) -> Store:
    """A store seeded with site/telescope/instrument/investigators."""
    from tests.test_maintenance import seed_assets

    seed_assets(store)
    return store


def run_cmd(db: Path, command: str, *, actor: str = "ops") -> int:
    """Run one CLI command line (shlex-split) against ``db`` as ``actor``."""
    return main(["--db", str(db), "--actor", actor, *shlex.split(command)])


def run_json(db: Path, capsys: pytest.CaptureFixture[str], command: str) -> Any:
    """Run a read command with --json and return the parsed payload."""
    capsys.readouterr()
    assert main(["--db", str(db), "--json", *shlex.split(command)]) == 0
    return json.loads(capsys.readouterr().out)


def json_cmd(
    db: Path, capsys: pytest.CaptureFixture[str], command: str, actor: str = "ops"
) -> tuple[int, Any]:
    """Run one CLI command with --json; return (exit code, parsed payload)."""
    capsys.readouterr()
    code = main(["--db", str(db), "--actor", actor, "--json", *shlex.split(command)])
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


def seed_network_cli(db: Path) -> None:
    for command in NETWORK_COMMANDS:
        assert run_cmd(db, command) == 0, command


@pytest.fixture()
def blank_db(tmp_path: Path) -> Path:
    """An unseeded database path for CLI tests that build their own setup."""
    return tmp_path / "n.db"


@pytest.fixture()
def db(blank_db: Path) -> Path:
    """A database seeded through the CLI with the shared network setup."""
    seed_network_cli(blank_db)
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
    from astrovault import instruments, people, shifts, sites, staff, targets, telescopes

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
def report_store(store: Store) -> Store:
    """The hand-computed reporting scenario (tests/report_seed.py)."""
    from tests.report_seed import seed_report_scenario

    seed_report_scenario(store)
    return store


@pytest.fixture()
def roster(store: Store) -> Store:
    """Site cerro-alto with op-1 (operator) and op-2 (engineer) on staff."""
    make_site(store)
    make_staff(store)
    make_staff(store, "op-2", staff_role="engineer")
    return store


@pytest.fixture()
def allocation_id(store: Store) -> int:
    """Accepted proposal, tel-1/cam-1, one awarded allocation (10 hours)."""
    from tests.test_runs import seed_network

    return seed_network(store)


@pytest.fixture()
def run_with_target(store: Store) -> Store:
    """run-1 booked on tel-1/cam-1 with m31 planned (tests/test_exposures.py)."""
    from tests.test_exposures import seed_run_with_target

    seed_run_with_target(store)
    return store


@pytest.fixture()
def rich_store(store: Store) -> Store:
    """The rich portability scenario (tests/test_portability.py seed_rich)."""
    from tests.test_portability import seed_rich

    seed_rich(store)
    return store


@pytest.fixture()
def people_store(store: Store) -> Store:
    """Institution and investigators seeded (tests/test_proposals.py)."""
    from tests.test_proposals import seed_people

    seed_people(store)
    return store


@pytest.fixture()
def telescope_store(store: Store) -> Store:
    """Site and telescope seeded (tests/test_registry.py)."""
    from tests.test_registry import seed_telescope

    seed_telescope(store)
    return store


@pytest.fixture()
def cycle_store(store: Store) -> Store:
    """People and an open proposal cycle seeded (tests/test_proposals.py)."""
    from tests.test_proposals import seed_cycle

    seed_cycle(store)
    return store
