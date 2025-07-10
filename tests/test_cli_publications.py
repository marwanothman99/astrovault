"""Publication/bibliography CLI end to end on the seeded network.

The network seed has prop-1 allocated on tel-1 at Cerro Alto, so the
acknowledgement, impact, and unpublished flows run against real
links. Partial answers exit 1 with the full payload printed; strict
mode proves publication mutations need registry-write and
bibliography import needs the import permission.
"""

from pathlib import Path

import pytest

from astrovault.cli import main
from tests.conftest import json_cmd, run_cmd, run_strict


def test_publication_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run_cmd(
            db,
            "publication create pub-1 --title 'Transits of a Distant World' "
            "--kind journal-article --journal 'Journal of Examples' "
            "--doi 10.12345/example.1 --arxiv-id 2401.01234 --drafted-on 2027-01-10",
            capsys=capsys,
        )
        == 0
    )
    assert (
        run_cmd(
            db, "publication add-author pub-1 --investigator pi-1 --corresponding", capsys=capsys
        )
        == 0
    )
    assert (
        run_cmd(db, "publication add-author pub-1 --external-name 'Doe, Jane'", capsys=capsys) == 0
    )
    code, payload = json_cmd(db, capsys, "publication authors pub-1")
    assert code == 0 and payload["total"] == 2
    ids = [record["id"] for record in payload["records"]]
    assert (
        run_cmd(db, f"publication reorder-authors pub-1 --order {ids[1]},{ids[0]}", capsys=capsys)
        == 0
    )
    assert run_cmd(db, "publication status pub-1 submitted --on 2027-02-01", capsys=capsys) == 0
    assert run_cmd(db, "publication status pub-1 in-review --on 2027-02-15", capsys=capsys) == 0
    assert run_cmd(db, "publication status pub-1 accepted --on 2027-05-01", capsys=capsys) == 0
    assert run_cmd(db, "publication status pub-1 published --on 2027-08-01", capsys=capsys) == 0
    assert (
        run_cmd(
            db,
            "publication record-citations pub-1 --count 25 --source ads --at 2027-09-01T00:00:00Z",
            capsys=capsys,
        )
        == 0
    )
    assert run_cmd(db, "publication link-proposal pub-1 --proposal prop-1", capsys=capsys) == 0
    code, shown = json_cmd(db, capsys, "publication show pub-1")
    assert code == 0 and shown["status"] == "published" and shown["year"] == 2027
    assert shown["citation_count"] == 25 and shown["author_count"] == 2
    code, listing = json_cmd(db, capsys, "publication list --kind journal-article")
    assert code == 0 and listing["total"] == 1
    code, impact = json_cmd(db, capsys, "publication impact")
    assert code == 0 and impact["published"] == 1
    assert impact["per_telescope"][0]["group_code"] == "tel-1"
    code, timing = json_cmd(db, capsys, "publication time-to-publication")
    assert code == 0 and timing["publications_measured"] == 1


def test_publication_cli_partial_and_errors(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run_cmd(
            db,
            "publication create pub-1 --title T --kind preprint --drafted-on 2027-01-10",
            capsys=capsys,
        )
        == 0
    )
    # No links yet: acknowledgement warns and exits 1, payload printed.
    code, payload = json_cmd(db, capsys, "publication acknowledgement pub-1")
    assert code == 1 and payload["ok"] is False
    assert "no linked proposals" in payload["warnings"]
    # The seeded allocation is old relative to a far-future as-of.
    code, payload = json_cmd(
        db, capsys, "publication unpublished --older-than-months 36 --as-of 2035-01-01"
    )
    assert code == 1 and payload["unpublished_allocations"] == 1
    # Validation and state errors keep their exit codes.
    assert (
        run_cmd(db, "publication create pub-2 --title T --kind report --doi nope", capsys=capsys)
        == 2
    )
    assert run_cmd(db, "publication status pub-1 published --on 2027-02-01", capsys=capsys) == 1
    assert run_cmd(db, "publication show pub-ghost", capsys=capsys) == 1
    assert run_cmd(db, "publication update pub-1 --doi not-a-doi", capsys=capsys) == 2
    assert (
        run_cmd(db, "publication record-citations pub-1 --count 5 --source ads", capsys=capsys) == 0
    )
    assert (
        run_cmd(db, "publication record-citations pub-1 --count 4 --source ads", capsys=capsys) == 1
    )


def test_bibliography_cli_export_import(
    db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "refs.bib"
    source.write_text(
        "@article{doe2027, author = {Doe, Jane}, title = {Transits}, "
        "journal = {Journal of Examples}, year = {2027}, "
        "doi = {10.12345/example.1}}\n"
        "@article{bad, title = {Broken}, doi = {10.12345/example.1}}\n",
        encoding="utf-8",
    )
    # Duplicate DOI: exit 1, rolled back.
    code, payload = json_cmd(db, capsys, f"bibliography import {source}")
    assert code == 1 and payload["failed"] == 1 and payload["applied"] == 0
    code, payload = json_cmd(db, capsys, f"bibliography import {source} --skip-invalid")
    assert code == 1 and payload["applied"] == 1
    capsys.readouterr()
    assert main(["--db", str(db), "bibliography", "export"]) == 0
    out = capsys.readouterr().out
    assert "@article{doe2027," in out and "Doe, Jane" in out
    code, payload = json_cmd(db, capsys, "bibliography export --kind preprint")
    assert code == 0 and payload == ""


def test_publication_cli_strict_permissions(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cmd(db, "actor create root --name Root --role admin", capsys=capsys) == 0
    assert (
        run_cmd(
            db, "actor create watcher --name Watcher --role observer", actor="root", capsys=capsys
        )
        == 0
    )
    assert (
        run_cmd(
            db,
            "actor create operator-1 --name Operator --role operator",
            actor="root",
            capsys=capsys,
        )
        == 0
    )
    create = "publication create pub-1 --title T --kind report"
    assert run_strict(db, create, actor="watcher") == 1
    capsys.readouterr()
    assert run_strict(db, create, actor="operator-1") == 0
    capsys.readouterr()
    # Bibliography import needs the import permission (operator holds it).
    assert run_strict(db, "bibliography import missing.bib", actor="watcher") == 1
    capsys.readouterr()
