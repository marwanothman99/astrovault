"""CLI end-to-end: releases, classification, metrics/health, strict mode."""

from pathlib import Path

from tests.conftest import json_cmd, run_cmd, run_json, run_strict

CHECKSUM = "a" * 64


def _seed_product(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    assert (
        run_cmd(
            db,
            f"product create prod-a --type reduced --pipeline reduce "
            f"--pipeline-version 2.0 --file data/prod-a.fits --size-bytes 100 "
            f"--checksum {CHECKSUM} --run run-1 --proprietary-until 2027-01-31",
            capsys=capsys,
        )
        == 0
    )
    assert run_cmd(db, "product validate prod-a", capsys=capsys) == 0


def test_release_cli_flow(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    _seed_product(db, capsys)
    code, payload = json_cmd(
        db,
        capsys,
        "release create dr1 --name 'Data Release One' --version-label DR1 "
        "--doi 10.12345/astrovault.dr1 --description First",
    )
    assert code == 0 and payload["status"] == "draft" and payload["item_count"] == 0
    assert run_cmd(db, "release add-item dr1 --product prod-a", capsys=capsys) == 0
    code, payload = json_cmd(db, capsys, "release items dr1")
    assert code == 0 and payload["total"] == 1
    assert payload["records"][0]["product_code"] == "prod-a"
    code, payload = json_cmd(db, capsys, "release manifest dr1")
    assert code == 0 and payload["item_count"] == 1 and payload["matches_stored"] is None
    code, payload = json_cmd(db, capsys, "release verify dr1")
    assert code == 1 and payload["verified"] is False and payload["reason"] == "not_published"
    assert run_cmd(db, "release freeze dr1", capsys=capsys) == 0
    code, payload = json_cmd(db, capsys, "release publish dr1 --published-on 2027-01-31")
    assert code == 1 and payload["published"] is False
    assert payload["embargoed_items"] == [
        {"product_code": "prod-a", "proprietary_until": "2027-01-31"}
    ]
    code, payload = json_cmd(db, capsys, "release publish dr1 --published-on 2027-02-01")
    assert code == 0 and payload["published"] is True and payload["manifest_sha256"]
    code, payload = json_cmd(db, capsys, "release verify dr1")
    assert code == 0 and payload["verified"] is True
    payload = run_json(db, capsys, "release show dr1")
    assert payload["status"] == "published" and payload["total_bytes"] == 100
    payload = run_json(db, capsys, "release list --status published")
    assert payload["total"] == 1
    payload = run_json(db, capsys, "release summary")
    assert payload["published_releases"] == 1 and payload["published_bytes"] == 100
    assert run_cmd(db, "release withdraw dr1 --reason superseded", capsys=capsys) == 0
    payload = run_json(db, capsys, "release show dr1")
    assert payload["status"] == "withdrawn"


def test_classification_cli_flow(db: Path, capsys, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _seed_product(db, capsys)
    code, payload = json_cmd(
        db,
        capsys,
        "classify-project create galaxies --name 'Galaxy Zoo' "
        "--source-description 'DR1 cutouts' --question 'What shape?' "
        "--option spiral=Spiral --option elliptical --option irregular "
        "--retirement-count 3 --consensus-threshold-bps 6667",
    )
    assert code == 0 and [row["option_code"] for row in payload["options"]] == [
        "spiral",
        "elliptical",
        "irregular",
    ]
    assert run_cmd(db, "classify-project add-option galaxies --option merger", capsys=capsys) == 0
    assert run_cmd(db, "classify-project status galaxies active", capsys=capsys) == 0
    assert (
        run_cmd(
            db,
            "subject create subj-1 --project galaxies --image images/subj-1.png "
            "--product prod-a",
            capsys=capsys,
        )
        == 0
    )
    assert (
        run_cmd(
            db,
            "subject create gold-1 --project galaxies --image images/gold-1.png "
            "--gold --gold-answer spiral",
            capsys=capsys,
        )
        == 0
    )
    payload = run_json(db, capsys, "subject list --project galaxies --gold")
    assert payload["total"] == 1 and payload["records"][0]["code"] == "gold-1"
    payload = run_json(db, capsys, "subject list --no-gold")
    assert payload["total"] == 1 and payload["records"][0]["code"] == "subj-1"
    for classifier, answer in [("vol-1", "spiral"), ("vol-2", "spiral")]:
        code, payload = json_cmd(
            db,
            capsys,
            f"classification record --subject subj-1 --classifier {classifier} "
            f"--answer {answer}",
        )
        assert code == 0 and payload["subject_status"] == "in-progress"
    code, payload = json_cmd(
        db,
        capsys,
        "classification record --subject subj-1 --classifier vol-1 --answer spiral",
    )
    assert code == 1  # duplicate vote, typed error on stderr
    capsys.readouterr()
    bulk = tmp_path / "votes.csv"
    bulk.write_text(
        "subject,classifier,answer,weight\n"
        "subj-1,vol-3,elliptical,1\n"
        "gold-1,vol-1,spiral,1\n"
        "gold-1,vol-2,elliptical,1\n"
        "subj-1,vol-9,square,1\n"
    )
    code, payload = json_cmd(db, capsys, f"classification import {bulk} --skip-invalid")
    assert code == 1 and payload["applied"] == 3 and payload["failed"] == 1
    assert payload["retired_no_consensus"] == 1
    payload = run_json(db, capsys, "subject consensus subj-1")
    assert payload["status"] == "retired-no-consensus" and payload["consensus_bps"] == 6666
    payload = run_json(db, capsys, "subject expert-queue --project galaxies")
    assert payload["total"] == 1 and payload["records"][0]["code"] == "subj-1"
    assert (
        run_cmd(db, "subject expert-verdict subj-1 --answer spiral", actor="vol-1", capsys=capsys)
        == 1
    )
    assert (
        run_cmd(
            db, "subject expert-verdict subj-1 --answer spiral", actor="expert-1", capsys=capsys
        )
        == 0
    )
    payload = run_json(db, capsys, "classify-project progress galaxies")
    assert payload["subjects"] == 2 and payload["gold_subjects"] == 1
    assert payload["subjects_by_status"]["expert-resolved"] == 1
    payload = run_json(db, capsys, "classification stats vol-1")
    assert payload["gold_accuracy_bps"] == 10_000 and payload["suggested_weight"] == 1
    payload = run_json(db, capsys, "classification leaderboard --project galaxies")
    assert payload["total"] == 3 and payload["records"][0]["classifier_id"] == "vol-1"
    payload = run_json(db, capsys, "classification weight-suggestions")
    assert payload["records"][0]["classifier_id"] == "vol-1"
    payload = run_json(db, capsys, "classification list --subject subj-1")
    assert payload["total"] == 3
    payload = run_json(db, capsys, "classify-project list --status active")
    assert payload["total"] == 1
    payload = run_json(db, capsys, "classify-project show galaxies")
    assert payload["subject_count"] == 2


def test_metrics_and_health_include_releases(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    _seed_product(db, capsys)
    assert run_cmd(db, "release create dr1 --name Release --version-label DR1", capsys=capsys) == 0
    assert run_cmd(db, "release add-item dr1 --product prod-a", capsys=capsys) == 0
    assert run_cmd(db, "release freeze dr1", capsys=capsys) == 0
    assert run_cmd(db, "release publish dr1 --published-on 2027-02-01", capsys=capsys) == 0
    assert (
        run_cmd(
            db,
            "classify-project create galaxies --name Zoo --source-description cutouts "
            "--question Shape? --option spiral --option elliptical --retirement-count 2",
            capsys=capsys,
        )
        == 0
    )
    assert run_cmd(db, "classify-project status galaxies active", capsys=capsys) == 0
    assert run_cmd(db, "subject create subj-1 --project galaxies --image i.png", capsys=capsys) == 0
    assert (
        run_cmd(
            db,
            "classification record --subject subj-1 --classifier vol-1 --answer spiral",
            capsys=capsys,
        )
        == 0
    )
    metrics = run_json(db, capsys, "metrics")
    assert metrics["by_status"]["data_release"] == {"published": 1}
    assert metrics["by_status"]["classification_project"] == {"active": 1}
    assert metrics["by_status"]["classification_subject"] == {"in-progress": 1}
    assert metrics["releases"]["published_releases"] == 1
    assert metrics["releases"]["release_items"] == 1
    assert metrics["releases"]["pending_classifications"] == 1
    assert metrics["releases"]["consensus_subjects"] == 0
    health = run_json(db, capsys, "health")
    assert health["status"] == "ok" and health["schema_version"] == 15
    assert health["counts"]["data_releases"] == 1
    assert health["counts"]["classification_options"] == 2
    assert health["counts"]["classifications"] == 1
    assert health["releases"]["active_classification_projects"] == 1


def test_strict_actor_permissions(blank_db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    assert run_cmd(blank_db, "actor create boss --name Boss --role admin", capsys=capsys) == 0
    assert (
        run_cmd(blank_db, "actor create watcher --name Watcher --role observer", capsys=capsys) == 0
    )
    assert (
        run_cmd(blank_db, "actor create operator --name Operator --role operator", capsys=capsys)
        == 0
    )
    create = "release create dr1 --name Release --version-label DR1"
    assert run_strict(blank_db, create, actor="watcher") == 1
    capsys.readouterr()
    assert run_strict(blank_db, create, actor="operator") == 0
    capsys.readouterr()
    project = (
        "classify-project create galaxies --name Zoo --source-description cutouts "
        "--question Shape? --option spiral --option elliptical"
    )
    assert run_strict(blank_db, project, actor="watcher") == 1
    capsys.readouterr()
    assert run_strict(blank_db, project, actor="operator") == 0
    capsys.readouterr()
