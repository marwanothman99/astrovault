import json
from pathlib import Path

import pytest

from astrovault.cli import main
from tests.conftest import SITE_CMD, TELESCOPE_CMD, run_cmd, run_json


def test_end_to_end_registry(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cmd(blank_db, SITE_CMD) == 0
    assert "cerro-alto" in capsys.readouterr().out
    assert run_cmd(blank_db, TELESCOPE_CMD) == 0
    payload = run_json(blank_db, capsys, "site list")
    assert payload["total"] == 1
    assert payload["records"][0]["code"] == "cerro-alto"
    assert run_json(blank_db, capsys, "health")["status"] == "ok"


def test_exit_codes(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Missing actor on a mutation: unusable input, exit 2.
    assert (
        main(
            [
                "--db",
                str(blank_db),
                "site",
                "create",
                "x-site",
                "--name",
                "X",
                "--latitude",
                "0",
                "--longitude",
                "0",
                "--elevation-m",
                "0",
            ]
        )
        == 2
    )
    assert "actor_required" in capsys.readouterr().err
    # Unknown record: negative answer, exit 1.
    assert run_cmd(blank_db, "site show nowhere") == 1
    assert "site_not_found" in capsys.readouterr().err
    # Invalid code: exit 2, JSON error shape when requested.
    assert main(["--db", str(blank_db), "--json", "site", "show", "BAD CODE"]) == 2
    assert json.loads(capsys.readouterr().err)["error"] == "invalid_code"


def test_main_reuses_cached_parser_without_leaking_append_defaults(
    db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Repeated main() calls share one parser; append defaults stay fresh.

    Building the parser costs ~0.1s, so main() caches it. The cache is
    only safe if per-parse state cannot leak between calls: an
    ``action="append"`` flag given once must not reappear in the next
    command that omits it.
    """
    from astrovault.cli import _cached_parser, build_parser

    assert _cached_parser() is _cached_parser()
    assert build_parser() is not build_parser()
    base = "job create {code} --pipeline reduce --pipeline-version 1 --run run-1"
    assert run_cmd(db, base.format(code="job-a")) == 0
    assert run_cmd(db, base.format(code="job-b") + " --depends-on job-a") == 0
    assert run_cmd(db, base.format(code="job-c")) == 0
    graph = run_json(db, capsys, "job graph")
    edges = {(edge["job_code"], edge["depends_on_code"]) for edge in graph["edges"]}
    assert edges == {("job-b", "job-a")}
