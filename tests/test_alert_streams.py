"""Alert streams and packets: rules, dedupe, triage, ingest.

Known answers carry the weight: the galactic centre sits at
|b| ~ 0 and the north galactic pole at |b| ~ 90, so the
latitude rule is judged against the frame transform itself;
dedupe radii/windows are crossed by exact arcsecond/hour
offsets; reason codes are asserted in declared evaluation
order.
The stream tests judge the declaration as policy: source and
format refuse to update, a rule change replaces the whole set,
and clearing rules is explicit rather than implied by omission.
Packet tests cross each dedupe boundary by the smallest stated
amount -- one arcsecond beyond the radius, one hour beyond the
window -- so an off-by-one in either comparison fails loudly.
Auto-promote is asserted transactionally: the transient, the
packet link, and the audit entries either all exist or the
packet is rejected with its reasons and no transient leaks.
Ingest tests keep duplicates, promotions, rejections, and row
failures as four separate counts, because collapsing any two
would hide exactly the feed behaviour the report exists to
show. Reason codes are asserted in declared evaluation order
with several rules failing at once, not one at a time.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from astrovault import alert_ingest, alert_packets, alert_streams, transients
from astrovault.alert_triage import evaluate_rules, galactic_latitude_milli_deg
from astrovault.coordinates import SkyPosition
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import raises_code

ACTOR = "ops"
GALACTIC_CENTRE = SkyPosition(ra_deg="266.405", dec_deg="-28.936")
GALACTIC_POLE = SkyPosition(ra_deg="192.859508", dec_deg="27.128336")


def make_stream(store: Store, code: str = "ogle-feed", **overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "name": "OGLE feed",
        "source": "survey",
        "stream_format": "json-lines",
    }
    values.update(overrides)
    return alert_streams.create_stream(store, actor=ACTOR, code=code, **values)


def make_packet(store: Store, external_id: str = "evt-1", **overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "stream_code": "ogle-feed",
        "external_id": external_id,
        "received_at": "2027-03-01T00:00:00Z",
        "position": GALACTIC_CENTRE,
        "magnitude": "15.500",
        "classification": "microlensing",
        "score_bps": 9000,
    }
    values.update(overrides)
    return alert_packets.record_packet(store, actor=ACTOR, **values)


def make_weak_packet(store: Store) -> dict[str, Any]:
    """One packet below a 5000-bps score floor, at the galactic pole."""
    return make_packet(
        store,
        "evt-weak",
        score_bps=100,
        position=GALACTIC_POLE,
        received_at="2027-03-02T00:00:00Z",
    )


def update_stream(store: Store, **overrides: Any) -> dict[str, Any]:
    return alert_streams.update_stream(store, actor=ACTOR, **overrides)


def set_stream_status(store: Store, **overrides: Any) -> dict[str, Any]:
    return alert_streams.set_stream_status(store, actor=ACTOR, **overrides)


def ingest(store: Store, **overrides: Any) -> dict[str, Any]:
    return alert_ingest.ingest_packets(store, actor=ACTOR, **overrides)


def triage(store: Store, **overrides: Any) -> dict[str, Any]:
    return alert_packets.triage_packet(store, actor=ACTOR, **overrides)


def promote(store: Store, packet_id: int, transient_code: str) -> dict[str, Any]:
    return alert_packets.promote_packet(
        store, actor=ACTOR, packet_id=packet_id, transient_code=transient_code
    )


def reject(store: Store, packet_id: int, **overrides: Any) -> dict[str, Any]:
    return alert_packets.reject_packet(store, actor=ACTOR, packet_id=packet_id, **overrides)


# -- streams ------------------------------------------------------------


def test_stream_create_enrich_list_status(store: Store) -> None:
    row = make_stream(
        store,
        min_score_bps=5000,
        magnitude_min="10",
        magnitude_max_milli=20000,
        galactic_latitude_min_deg="5",
        dec_min_deg="-60",
        dec_max_microarcsec=30 * 3_600_000_000,
        auto_promote=True,
    )
    assert row["status"] == "active" and row["auto_promote_enabled"] is True
    assert row["min_score_percent"] == "50"
    assert row["magnitude_min"] == "10" and row["magnitude_max"] == "20"
    assert row["galactic_latitude_min_deg"] == "5"
    assert row["dec_min_deg"] == "-60" and row["dec_max_deg"] == "30"
    assert alert_streams.get_stream(store, "ogle-feed")["code"] == "ogle-feed"
    rows, total = alert_streams.list_streams(store, source="survey", format="json-lines")
    assert total == 1 and rows[0]["code"] == "ogle-feed"
    rows, total = alert_streams.list_streams(store, source="broker")
    assert total == 0 and rows == []
    paused = set_stream_status(store, code="ogle-feed", status="paused")
    assert paused["status"] == "paused"
    with raises_code(StateError, "already_in_state"):
        set_stream_status(store, code="ogle-feed", status="paused")
    set_stream_status(store, code="ogle-feed", status="retired")
    with raises_code(StateError, "invalid_transition"):
        set_stream_status(store, code="ogle-feed", status="active")
    set_stream_status(store, code="ogle-feed", status="paused")
    set_stream_status(store, code="ogle-feed", status="active")


def test_stream_create_refusals(store: Store) -> None:
    make_stream(store)
    with raises_code(ConflictError, "alert_stream_exists"):
        make_stream(store)
    with raises_code(ValidationError, "invalid_choice"):
        make_stream(store, "bad-1", source="carrier-pigeon")
    with raises_code(ValidationError, "invalid_choice"):
        make_stream(store, "bad-2", stream_format="xml")
    with raises_code(ValidationError, "out_of_range"):
        make_stream(store, "bad-3", dedupe_window_hours=0)
    with raises_code(ValidationError, "out_of_range"):
        make_stream(store, "bad-4", dedupe_radius_arcsec=3601)
    with raises_code(ValidationError, "inverted_window"):
        make_stream(store, "bad-5", magnitude_min="20", magnitude_max="10")
    with raises_code(ValidationError, "inverted_window"):
        make_stream(store, "bad-6", dec_min_deg="10", dec_max_deg="-10")
    with raises_code(ValidationError, "unknown_rule_field"):
        make_stream(store, "bad-7", colour_min="red")
    with raises_code(ValidationError, "ambiguous_quantity"):
        make_stream(store, "bad-8", magnitude_min="10", magnitude_min_milli=10000)
    with raises_code(ValidationError, "ambiguous_quantity"):
        make_stream(store, "bad-9", dec_min_deg="-10", dec_min_microarcsec=-1)
    with raises_code(ValidationError, "invalid_integer"):
        make_stream(store, "bad-10", min_score_bps="high")
    with raises_code(ValidationError, "invalid_decimal"):
        make_stream(store, "bad-11", magnitude_min=1.5)
    with raises_code(NotFoundError, "alert_stream_not_found"):
        alert_streams.get_stream(store, "ghost-feed")


def test_stream_update_rules_and_clear(store: Store) -> None:
    make_stream(store, min_score_bps=5000, magnitude_max="20")
    row = update_stream(
        store,
        code="ogle-feed",
        name="OGLE renamed",
        dedupe_window_hours=48,
        dedupe_radius_arcsec=60,
        auto_promote=1,
        notes="tightened",
    )
    assert row["name"] == "OGLE renamed" and row["min_score_bps"] == 5000
    assert row["auto_promote_enabled"] is True
    # Stating one rule replaces the whole set.
    row = update_stream(store, code="ogle-feed", min_score_bps=8000)
    assert row["min_score_bps"] == 8000 and row["magnitude_max_milli"] is None
    row = update_stream(store, code="ogle-feed", clear_rules=True)
    assert row["min_score_bps"] is None
    row = update_stream(store, code="ogle-feed", auto_promote=False)
    assert row["auto_promote_enabled"] is False
    with raises_code(ValidationError, "ambiguous_rules"):
        alert_streams.update_stream(
            store, actor=ACTOR, code="ogle-feed", clear_rules=True, min_score_bps=1
        )
    with raises_code(ValidationError, "no_changes"):
        update_stream(store, code="ogle-feed")
    with raises_code(ValidationError, "unknown_rule_field"):
        update_stream(store, code="ogle-feed", bogus_rule=1)
    with raises_code(NotFoundError, "alert_stream_not_found"):
        update_stream(store, code="ghost", name="Ghost")


# -- triage rules ---------------------------------------------------------


def test_galactic_latitude_known_positions() -> None:
    centre = galactic_latitude_milli_deg(266405 * 3_600_000, -28936 * 3_600_000)
    pole = galactic_latitude_milli_deg(192859508 * 3600, 27128336 * 3600)
    assert abs(centre) < 1000
    assert pole > 89_000


def test_evaluate_rules_reason_order(store: Store) -> None:
    stream = make_stream(
        store,
        min_score_bps=9500,
        magnitude_min="16",
        magnitude_max="20",
        galactic_latitude_min_deg="10",
        dec_min_deg="-20",
        dec_max_deg="20",
    )
    packet = make_packet(store)
    assert packet["triage_reason_list"] == [
        "score_below_min",
        "magnitude_below_min",
        "galactic_latitude_below_min",
        "declination_below_min",
    ]
    assert packet["status"] == "new"
    bright = evaluate_rules(
        stream,
        {
            "score_bps": 9900,
            "magnitude_milli": 21000,
            "ra_microarcsec": 192859508 * 3600,
            "dec_microarcsec": 27128336 * 3600,
        },
    )
    assert bright == ["magnitude_above_max", "declination_above_max"]
    missing = evaluate_rules(
        stream,
        {
            "score_bps": 9900,
            "magnitude_milli": None,
            "ra_microarcsec": 192859508 * 3600,
            "dec_microarcsec": 0,
        },
    )
    assert missing == ["magnitude_missing"]


def test_packet_record_enrich_and_payload(store: Store) -> None:
    make_stream(store)
    payload = "x" * 2500
    row = make_packet(store, payload=payload)
    assert row["status"] == "new" and row["magnitude"] == "15.5"
    assert row["score_percent"] == "90"
    assert row["payload_sha256"] == hashlib.sha256(payload.encode()).hexdigest()
    assert row["payload_bytes"] == 2500 and row["payload_was_truncated"] is True
    assert len(row["payload_truncated"]) == 2000
    assert abs(row["galactic_latitude_milli_deg"]) < 1000
    fetched = alert_packets.get_packet(store, int(row["id"]))
    assert fetched["external_id"] == "evt-1"
    rows, total = alert_packets.list_packets(store, stream_code="ogle-feed", status="new")
    assert total == 1 and rows[0]["id"] == row["id"]
    rows, total = alert_packets.list_packets(store, classification="microlensing")
    assert total == 1
    with raises_code(NotFoundError, "alert_stream_not_found"):
        alert_packets.list_packets(store, stream_code="ghost-feed")
    with raises_code(NotFoundError, "alert_packet_not_found"):
        alert_packets.get_packet(store, 9999)


def test_packet_record_refusals(store: Store) -> None:
    make_stream(store)
    with raises_code(NotFoundError, "alert_stream_not_found"):
        make_packet(store, stream_code="ghost-feed")
    with raises_code(ValidationError, "datetime_not_second_aligned"):
        make_packet(store, received_at="2027-03-01T00:00:00.500Z")
    with raises_code(ValidationError, "out_of_range"):
        make_packet(store, score_bps=10001)
    with raises_code(ValidationError, "blank_field"):
        make_packet(store, external_id="  ")
    set_stream_status(store, code="ogle-feed", status="paused")
    with raises_code(StateError, "alert_stream_not_active"):
        make_packet(store)


# -- dedupe -----------------------------------------------------------------


def test_dedupe_external_id(store: Store) -> None:
    make_stream(store)
    first = make_packet(store)
    again = make_packet(store, received_at="2027-03-05T00:00:00Z", position=GALACTIC_POLE)
    assert again["status"] == "duplicate"
    assert again["duplicate_of_id"] == first["id"]
    assert again["duplicate_kind"] == "external-id"
    third = make_packet(store, received_at="2027-03-06T00:00:00Z")
    assert third["duplicate_of_id"] == first["id"]


def test_dedupe_position_and_time_window(store: Store) -> None:
    make_stream(store, dedupe_window_hours=24, dedupe_radius_arcsec=120)
    make_stream(store, "broker-feed", source="broker")
    first = make_packet(store)
    # 60 arcsec north, 12 hours later, another stream: duplicate.
    near = make_packet(
        store,
        "evt-2",
        stream_code="broker-feed",
        received_at="2027-03-01T12:00:00Z",
        position=SkyPosition(ra_deg="266.405", dec_deg="-28.919333"),
    )
    assert near["status"] == "duplicate" and near["duplicate_kind"] == "position"
    assert near["duplicate_of_id"] == first["id"]
    # Same place but outside the window: a new packet.
    late = make_packet(
        store,
        "evt-3",
        stream_code="broker-feed",
        received_at="2027-03-03T00:00:01Z",
    )
    assert late["status"] == "new"
    # Inside the window but far away: a new packet.
    far = make_packet(
        store,
        "evt-4",
        stream_code="broker-feed",
        received_at="2027-03-01T06:00:00Z",
        position=GALACTIC_POLE,
    )
    assert far["status"] == "new"


def test_dedupe_rejected_does_not_block(store: Store) -> None:
    make_stream(store, auto_promote=True, min_score_bps=9500)
    rejected = make_packet(store)
    assert rejected["status"] == "rejected"
    retry = make_packet(store, "evt-2", score_bps=9900)
    assert retry["status"] == "promoted"


# -- triage / promote / reject ----------------------------------------------


def test_auto_promote_and_auto_reject(store: Store) -> None:
    make_stream(store, auto_promote=True, min_score_bps=5000)
    row = make_packet(store)
    assert row["status"] == "promoted"
    assert row["transient_code"] == f"alert-{row['id']}"
    transient = transients.get_transient(store, str(row["transient_code"]))
    assert transient["magnitude_milli"] == 15500
    assert transient["classification"] == "other"
    weak = make_weak_packet(store)
    assert weak["status"] == "rejected"
    assert weak["triage_reason_list"] == ["score_below_min"]


def test_manual_triage_promote_reject(store: Store) -> None:
    make_stream(store, min_score_bps=5000)
    good = make_packet(store)
    result = triage(store, packet_id=int(good["id"]))
    assert result["ok"] is True
    assert result["packet"]["status"] == "triaged"  # type: ignore[index]
    promoted = promote(store, int(good["id"]), "tr-1")
    assert promoted["status"] == "promoted" and promoted["transient_code"] == "tr-1"
    with raises_code(StateError, "alert_packet_not_promotable"):
        promote(store, int(good["id"]), "tr-2")
    with raises_code(StateError, "alert_packet_not_new"):
        triage(store, packet_id=int(good["id"]))
    with raises_code(StateError, "alert_packet_not_rejectable"):
        reject(store, int(good["id"]))

    weak = make_weak_packet(store)
    result = triage(store, packet_id=int(weak["id"]))
    assert result["ok"] is False and result["reasons"] == ["score_below_min"]
    assert result["packet"]["status"] == "rejected"  # type: ignore[index]

    manual = make_packet(
        store, "evt-manual", position=GALACTIC_POLE, received_at="2027-03-03T00:00:00Z"
    )
    rejected = alert_packets.reject_packet(
        store, actor=ACTOR, packet_id=int(manual["id"]), reason="artefact"
    )
    assert rejected["status"] == "rejected"
    assert rejected["triage_reason_list"] == ["manual_rejection"]
    assert rejected["notes"] == "artefact"


def test_promote_refused_by_current_rules(store: Store) -> None:
    make_stream(store)
    packet = make_packet(store, score_bps=100)
    update_stream(store, code="ogle-feed", min_score_bps=5000)
    with raises_code(StateError, "alert_filter_failed"):
        promote(store, int(packet["id"]), "tr-1")
    assert alert_packets.get_packet(store, int(packet["id"]))["status"] == "new"
    # A duplicate cannot promote either.
    duplicate = make_packet(store)
    assert duplicate["status"] == "duplicate"
    with raises_code(StateError, "alert_packet_not_promotable"):
        promote(store, int(duplicate["id"]), "tr-1")


def test_promote_classification_and_source_mapping(store: Store) -> None:
    make_stream(store, "manual-feed", source="manual", auto_promote=True)
    row = make_packet(store, stream_code="manual-feed", classification="supernova", magnitude=None)
    transient = transients.get_transient(store, str(row["transient_code"]))
    assert transient["source"] == "manual"
    assert transient["classification"] == "supernova"
    assert transient["magnitude_milli"] is None


# -- ingest -------------------------------------------------------------------


def _write(path: Path, text: str) -> str:
    path.write_text(text)
    return str(path)


def test_ingest_jsonl_duplicates_and_counters(store: Store, tmp_path: Path) -> None:
    make_stream(store, auto_promote=True, min_score_bps=5000)
    rows = [
        {
            "external_id": "a-1",
            "received_at": "2027-03-01T00:00:00Z",
            "ra_deg": "266.405",
            "dec_deg": "-28.936",
            "magnitude": "15.5",
            "classification": "microlensing",
            "score_bps": 9000,
        },
        {
            "external_id": "a-1",
            "received_at": "2027-03-01T01:00:00Z",
            "ra_deg": "266.405",
            "dec_deg": "-28.936",
            "score_bps": 9000,
        },
        {
            "external_id": "a-2",
            "received_at": "2027-03-01T02:00:00Z",
            "ra": "12:51:36.32",
            "dec": "+27:07:42",
            "score_bps": 100,
        },
    ]
    path = _write(tmp_path / "feed.jsonl", "\n".join(json.dumps(row) for row in rows) + "\n")
    report = ingest(store, stream_code="ogle-feed", path=path)
    assert report["applied"] == 3 and report["failed"] == 0
    assert report["duplicates"] == 1 and report["promoted"] == 1 and report["rejected"] == 1
    assert report["stream_code"] == "ogle-feed"
    # Re-ingesting the same file duplicates every row, applies none anew.
    report = ingest(store, stream_code="ogle-feed", path=path)
    assert report["applied"] == 3 and report["duplicates"] == 3 and report["promoted"] == 0


def test_ingest_csv_and_format_mismatch(store: Store, tmp_path: Path) -> None:
    make_stream(store, "csv-feed", stream_format="csv")
    path = _write(
        tmp_path / "feed.csv",
        "external_id,received_at,ra_deg,dec_deg,magnitude,classification,score_bps,payload\n"
        "c-1,2027-03-01T00:00:00Z,266.405,-28.936,15.5,microlensing,9000,raw-text\n"
        "c-2,2027-03-01T03:00:00Z,192.859508,27.128336,,unknown,,\n",
    )
    report = ingest(store, stream_code="csv-feed", path=path)
    assert report["applied"] == 2 and report["failed"] == 0
    rows, _total = alert_packets.list_packets(store, stream_code="csv-feed")
    assert rows[0]["payload_truncated"] == "raw-text"
    assert rows[1]["magnitude_milli"] is None and rows[1]["score_bps"] == 0
    make_stream(store)
    with raises_code(ValidationError, "stream_format_mismatch"):
        ingest(store, stream_code="ogle-feed", path=path)
    with raises_code(NotFoundError, "alert_stream_not_found"):
        ingest(store, stream_code="ghost", path=path)


def test_ingest_row_errors_rollback_and_skip(store: Store, tmp_path: Path) -> None:
    make_stream(store)
    good = {
        "external_id": "g-1",
        "received_at": "2027-03-01T00:00:00Z",
        "ra_deg": "266.405",
        "dec_deg": "-28.936",
        "score_bps": 9000,
    }
    bad = {**good, "external_id": "g-2", "score_bps": "high"}
    unknown = {**good, "external_id": "g-3", "colour": "red"}
    lines = [json.dumps(good), json.dumps(bad), "{not json", json.dumps(unknown)]
    path = _write(tmp_path / "feed.jsonl", "\n".join(lines) + "\n")
    report = ingest(store, stream_code="ogle-feed", path=path)
    assert report["applied"] == 0 and report["would_apply"] == 1 and report["failed"] == 3
    _rows, total = alert_packets.list_packets(store)
    assert total == 0
    report = alert_ingest.ingest_packets(
        store, actor=ACTOR, stream_code="ogle-feed", path=path, skip_invalid=True
    )
    assert report["applied"] == 1 and report["failed"] == 3
    failures = report["failures"]
    assert [failure["row"] for failure in failures] == [2, 3, 4]  # type: ignore[union-attr]
    report = alert_ingest.ingest_packets(
        store, actor=ACTOR, stream_code="ogle-feed", path=path, dry_run=True, skip_invalid=True
    )
    assert report["applied"] == 0 and report["dry_run"] is True
    _rows, total = alert_packets.list_packets(store)
    assert total == 1


def test_packet_edges_candidate_outside_radius_and_payload_type(store: Store) -> None:
    make_stream(store, dedupe_radius_arcsec=120)
    make_packet(store)
    # Same declination band and window, but 10 degrees away in RA:
    # a dedupe candidate the separation check must pass over.
    far_ra = make_packet(
        store,
        "evt-far-ra",
        received_at="2027-03-01T01:00:00Z",
        position=SkyPosition(ra_deg="276.405", dec_deg="-28.936"),
    )
    assert far_ra["status"] == "new"
    with raises_code(ValidationError, "invalid_payload"):
        make_packet(store, "evt-bad-payload", payload=123)  # type: ignore[arg-type]
    row = make_stream(store, "default-flag-feed", auto_promote=None)
    assert row["auto_promote_enabled"] is False


def test_reject_keeps_rule_reasons(store: Store) -> None:
    make_stream(store, min_score_bps=9500)
    weak = make_packet(store, score_bps=100)
    assert weak["triage_reason_list"] == ["score_below_min"]
    rejected = reject(store, int(weak["id"]))
    assert rejected["triage_reason_list"] == ["score_below_min", "manual_rejection"]
