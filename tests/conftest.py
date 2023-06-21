import json
import shlex
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from astrovault.cli import main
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


def run_cmd(db: Path, command: str, *, actor: str = "ops") -> int:
    """Run one CLI command line (shlex-split) against ``db`` as ``actor``."""
    return main(["--db", str(db), "--actor", actor, *shlex.split(command)])


def run_json(db: Path, capsys: pytest.CaptureFixture[str], command: str) -> Any:
    """Run a read command with --json and return the parsed payload."""
    assert main(["--db", str(db), "--json", *shlex.split(command)]) == 0
    return json.loads(capsys.readouterr().out)
