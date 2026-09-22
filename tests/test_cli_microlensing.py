"""CLI end to end: alert-stream/alert/microlensing, migration, metrics.

The CLI tests walk the operator path in order: declare a
stream, record packets against its rules, ingest a feed file,
triage what waited, then declare an event and take it through
prediction, threshold, observation, residuals, priority, and
follow-up. Exit codes are asserted beside payloads because a
report that exits zero while saying not-ok is a scripting
hazard. The migration test builds a database at the previous
schema with real rows, upgrades it, and only then exercises
the new tables, so the upgrade path is judged with data in
flight rather than on an empty file. Metrics assertions read
the rendered Prometheus text, not just the counts dictionary,
because the exposition format is the contract scrapers see.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from astrovault import alert_streams, sites
from astrovault.health import health as health_report
from astrovault.metrics import summary_counts
from astrovault.metrics_prometheus import render_prometheus
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from tests.conftest import json_cmd, run_cmd, store_at_latest, store_at_schema, table_names
from tests.test_alert_streams import make_packet, make_stream
from tests.test_microlensing import make_event


def cli_ok(db: Path, command: str) -> None:
    assert run_cmd(db, command) == 0, command


def json_ok(db: Path, capsys: pytest.CaptureFixture[str], command: str) -> dict:
    code, payload = json_cmd(db, capsys, command)
    assert code == 0, command
    return payload


def test_cli_alert_flow(db: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    cli_ok(
        db,
        "alert-stream create ogle-feed --name OGLE --source survey --format json-lines "
        "--min-score-bps 5000 --galactic-latitude-min-deg 5 --auto-promote",
    )
    payload = json_ok(db, capsys, "alert-stream show ogle-feed")
    assert payload["min_score_percent"] == "50"
    payload = json_ok(db, capsys, "alert-stream list --source survey")
    assert payload["total"] == 1
    # Galactic-centre packet fails the latitude rule: auto-rejected.
    code, payload = json_cmd(
        db,
        capsys,
        "alert record --stream ogle-feed --external-id evt-1 "
        "--received-at 2027-03-01T00:00:00Z --ra-deg 266.405 --dec-deg -28.936 "
        "--magnitude 15.5 --classification microlensing --score-bps 9000",
    )
    assert code == 0 and payload["status"] == "rejected"
    assert payload["triage_reason_list"] == ["galactic_latitude_below_min"]
    # Pole packet passes and auto-promotes.
    code, payload = json_cmd(
        db,
        capsys,
        "alert record --stream ogle-feed --external-id evt-2 "
        "--received-at 2027-03-01T01:00:00Z --ra-deg 192.859508 --dec-deg 27.128336 "
        "--magnitude 15.5 --score-bps 9000",
    )
    assert code == 0 and payload["status"] == "promoted"
    packet_id = payload["id"]
    payload = json_ok(db, capsys, f"alert packet-show {packet_id}")
    assert payload["transient_code"] == f"alert-{packet_id}"
    payload = json_ok(db, capsys, "alert packet-list --stream ogle-feed --status promoted")
    assert payload["total"] == 1
    # Ingest a duplicate plus a fresh packet.
    feed = tmp_path / "feed.jsonl"
    feed.write_text(
        "\n".join(
            json.dumps(row)
            for row in (
                {
                    "external_id": "evt-2",
                    "received_at": "2027-03-01T02:00:00Z",
                    "ra_deg": "192.859508",
                    "dec_deg": "27.128336",
                    "score_bps": 9000,
                },
                {
                    "external_id": "evt-3",
                    "received_at": "2027-03-01T03:00:00Z",
                    "ra_deg": "10",
                    "dec_deg": "10",
                    "score_bps": 9000,
                },
            )
        )
        + "\n"
    )
    payload = json_ok(db, capsys, f"alert ingest --stream ogle-feed {feed}")
    assert payload["duplicates"] == 1 and payload["promoted"] == 1
    # Stream lifecycle and rule clearing through the CLI.
    cli_ok(db, "alert-stream update ogle-feed --clear-rules --no-auto-promote")
    code, payload = json_cmd(db, capsys, "alert-stream show ogle-feed")
    assert payload["min_score_bps"] is None and payload["auto_promote_enabled"] is False
    cli_ok(db, "alert-stream status ogle-feed paused")
    assert (
        run_cmd(
            db,
            "alert record --stream ogle-feed --external-id evt-4 "
            "--received-at 2027-03-01T04:00:00Z --ra-deg 10 --dec-deg 10",
        )
        == 1
    )
    capsys.readouterr()


def test_cli_alert_manual_triage_promote_reject(
    db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli_ok(
        db,
        "alert-stream create manual-feed --name Manual --source manual --format csv "
        "--min-score-bps 5000",
    )
    code, payload = json_cmd(
        db,
        capsys,
        "alert record --stream manual-feed --external-id m-1 "
        "--received-at 2027-03-01T00:00:00Z --ra-deg 10 --dec-deg 10 --score-bps 9000",
    )
    assert code == 0 and payload["status"] == "new"
    packet_id = payload["id"]
    payload = json_ok(db, capsys, f"alert triage {packet_id}")
    assert payload["ok"] is True
    payload = json_ok(db, capsys, f"alert promote {packet_id} --transient tr-cli")
    assert payload["status"] == "promoted"
    code, payload = json_cmd(
        db,
        capsys,
        "alert record --stream manual-feed --external-id m-2 "
        "--received-at 2027-03-02T00:00:00Z --ra-deg 20 --dec-deg 20 --score-bps 100",
    )
    weak_id = payload["id"]
    code, payload = json_cmd(db, capsys, f"alert triage {weak_id}")
    assert code == 1 and payload["ok"] is False
    code, payload = json_cmd(
        db,
        capsys,
        "alert record --stream manual-feed --external-id m-3 "
        "--received-at 2027-03-03T00:00:00Z --ra-deg 30 --dec-deg 30 --score-bps 9000",
    )
    payload = json_ok(db, capsys, f"alert reject {payload['id']} --reason artefact")
    assert payload["status"] == "rejected"


def test_cli_microlensing_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli_ok(
        db,
        "target create var-1 --name Variable --object-type star --ra-deg 266.405 --dec-deg -28.936",
    )
    cli_ok(
        db,
        "microlensing create ml-1 --ra-deg 266.405 --dec-deg -28.936 --target var-1 "
        "--t0 61000 --u0 0.2 --te-days 20 --source-magnitude 18 --blend 10",
    )
    payload = json_ok(db, capsys, "microlensing show ml-1")
    assert payload["peak_magnitude_milli"] == 16213
    payload = json_ok(db, capsys, "microlensing list --status ongoing")
    assert payload["total"] == 1
    payload = json_ok(db, capsys, "microlensing predict ml-1 --mjd 61000")
    assert payload["predicted_magnitude_milli"] == 16213
    payload = json_ok(db, capsys, "microlensing threshold ml-1 --threshold-magnitude 17.5")
    assert payload["ok"] is True
    code, payload = json_cmd(db, capsys, "microlensing threshold ml-1 --threshold-magnitude 15")
    assert code == 1 and payload["ok"] is False
    cli_ok(db, "microlensing update ml-1 --u0 0.25 --notes corrected")
    code, payload = json_cmd(db, capsys, "microlensing show ml-1")
    assert payload["u0"] == "0.25"
    cli_ok(db, "microlensing update ml-1 --u0 0.2")
    # Photometry point at peak, linked and judged.
    cli_ok(db, "instrument create cam-9 --name Camera --kind imager")
    code, payload = json_cmd(
        db,
        capsys,
        "photometry record --target var-1 --at 2025-11-21T00:00:00Z --filter V "
        "--magnitude 16.213 --uncertainty 0.020 --instrument cam-9",
    )
    assert code == 0
    point_id = payload["id"]
    payload = json_ok(db, capsys, f"microlensing observe ml-1 --point {point_id}")
    assert payload["photometry_point_id"] == point_id
    observation_id = payload["id"]
    payload = json_ok(db, capsys, "microlensing observations ml-1")
    assert payload["total"] == 1
    payload = json_ok(db, capsys, "microlensing residuals ml-1")
    assert payload["ok"] is True and payload["chi2_milli"] == 0
    code, payload = json_cmd(db, capsys, "microlensing refit ml-1")
    assert code == 1 and payload["reason"] == "insufficient_points"
    payload = json_ok(db, capsys, "microlensing priority --as-of 2025-11-21T00:00:00Z")
    assert payload["rows"][0]["priority_score"] == 546
    code, payload = json_cmd(
        db,
        capsys,
        "microlensing followup ml-1 --followup-code fu-cli --telescope tel-1 "
        "--requested-minutes 120 --expires-at 2027-03-05T00:00:00Z --at 2027-03-01T00:00:00Z",
    )
    assert code == 0 and payload["status"] == "requested"
    assert payload["transient_code"] == "ml-1-tr"
    cli_ok(db, f"microlensing unlink {observation_id}")
    cli_ok(db, "microlensing status ml-1 peak-passed")
    payload = json_ok(db, capsys, "health")
    assert payload["schema_version"] == LATEST_VERSION == 27
    assert payload["counts"]["microlensing_events"] == 1


def test_metrics_health_prometheus_counts(store: Store) -> None:
    assert summary_counts(store)["microlensing"]["microlensing_events"] == 0  # type: ignore[index]
    make_stream(store, auto_promote=True)
    make_packet(store)
    make_packet(store)  # duplicate
    make_event(store)
    counts = summary_counts(store)["microlensing"]
    assert isinstance(counts, dict)
    assert counts["alert_streams"] == 1 and counts["active_alert_streams"] == 1
    assert counts["alert_packets"] == 2 and counts["promoted_alert_packets"] == 1
    assert counts["duplicate_alert_packets"] == 1
    assert counts["microlensing_events"] == 1 and counts["ongoing_microlensing_events"] == 1
    entities = health_report(store)["counts"]
    assert isinstance(entities, dict)
    assert entities["alert_packets"] == 2 and entities["microlensing_observations"] == 0
    text = render_prometheus(store)
    assert "astrovault_microlensing_alert_packets 2" in text
    assert "astrovault_microlensing_ongoing_microlensing_events 1" in text
    assert alert_streams.get_stream(store, "ogle-feed")["code"] == "ogle-feed"


def test_migration_27_upgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "legacy.db"
    with store_at_schema(path, monkeypatch, 26) as old:
        assert "alert_streams" not in table_names(old)
        sites.create_site(
            old,
            actor="ops",
            code="paranal",
            name="Paranal",
            latitude_deg=-24.6,
            longitude_deg=-70.4,
            elevation_m=2635,
        )
    with store_at_latest(path, monkeypatch) as upgraded:
        assert upgraded.schema_version() == 27
        names = table_names(upgraded)
        assert {
            "alert_streams",
            "alert_packets",
            "microlensing_events",
            "microlensing_observations",
        } <= names
        assert sites.get_site(upgraded, "paranal")["name"] == "Paranal"
        make_stream(upgraded)
        make_event(upgraded)
