"""Alert packets: dedupe, deterministic triage, promotion.

Every packet that arrives is stored. Dedupe runs in a declared
order: first the same external id on the same stream (the feed
re-sent itself), then position-plus-time against live packets
from any stream inside the receiving stream's radius and
window (two feeds reporting one sky event). A duplicate is
stored pointing at the earliest packet it duplicates; it is
never silently dropped and never promoted. Rejected packets do
not block position dedupe -- a re-alert after rejection is new
information -- but duplicates of duplicates point at the
original, not at an intermediate copy.

Triage evaluates the stream's declared rules in a fixed order
and stores the reason codes, so a rejection explains itself
from the row. With ``auto_promote`` the decision is applied in
the recording transaction: passing packets become transient
events (code ``alert-<packet id>``) and failing packets are
rejected with their reasons. Without it, packets wait as
``new`` with their preview reasons until ``triage_packet`` or
``promote_packet`` re-evaluates against the current rules.
Promotion is transactional: the transient, the packet link,
and both audit entries commit together or not at all.
Payload custody
---------------
The raw payload is evidence, not working data. Its SHA-256
covers the full text exactly as received, so a later dispute
about what the feed said can be settled against the provider's
own archive; storage keeps a truncated excerpt beside the byte
count and a was-truncated flag, enough to recognise the packet
without letting an unbounded feed field bloat every backup.
When a caller supplies no payload, the canonical JSON of the
core fields is hashed instead, so the hash column is never a
lie about an empty arrival.

Why duplicates are rows
-----------------------
Dropping a duplicate silently would make feed behaviour
invisible: a provider re-sending every packet doubles ingest
cost and halves trust in its timestamps, and that is only
visible if the copies are counted. Storing the duplicate with
its kind and target also keeps the audit question answerable --
which packet won, and why -- without replaying the dedupe
rules against a stream declaration that may since have changed.
Manual decisions stay manual. Triage and promotion re-evaluate
against the stream's current rules, because the operator
acting now is applying today's policy; but the preview reasons
stored at arrival remain on the row until then, so the packet
still shows how it looked when it landed. Rejecting by hand
appends its reason rather than replacing the rule reasons,
keeping both the machine judgement and the human one legible.
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from astrovault import transients
from astrovault import validation_dates as vd
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_engineering as ve
from astrovault import vocab_microlensing as vm
from astrovault.alert_triage import enrich_packet, evaluate_rules
from astrovault.astro import angular_separation_degrees
from astrovault.coordinates import MICROARCSEC_PER_DEGREE, SkyPosition, resolve_sky_position
from astrovault.errors import refuse, state
from astrovault.photometry_common import parse_magnitude
from astrovault.registry_shapes import child_lister
from astrovault.registry_write import fetch_by_id, insert_audited_row, update_row
from astrovault.store import Row, Store

_SOURCE_MAP = {"manual": "manual"}


def _exact_instant(value: str, field: str) -> str:
    """One received instant at exact-second precision, or refuse."""
    moment = vd.parse_datetime(value, field)
    if moment.microsecond:
        raise refuse(
            "datetime_not_second_aligned", f"{field} must be aligned to a whole second: {value!r}"
        )
    return vd.format_datetime(moment)


def _duplicate_of(store: Store, stream: Row, values: Row) -> tuple[int, str] | None:
    """Earliest live packet this arrival duplicates, and by which rule."""
    external = store.query_one(
        "SELECT id FROM alert_packets WHERE stream_code = ? AND external_id = ? "
        "AND status != 'duplicate' ORDER BY id LIMIT 1",
        (values["stream_code"], values["external_id"]),
    )
    if external is not None:
        return int(external["id"]), "external-id"
    received = vd.parse_datetime(str(values["received_at"]), "received_at")
    window = timedelta(hours=int(stream["dedupe_window_hours"]))
    radius_uas = int(stream["dedupe_radius_arcsec"]) * 1_000_000
    dec = int(values["dec_microarcsec"])
    candidates = store.query(
        "SELECT id, ra_microarcsec, dec_microarcsec FROM alert_packets "
        "WHERE status NOT IN ('duplicate', 'rejected') "
        "AND received_at >= ? AND received_at <= ? "
        "AND dec_microarcsec >= ? AND dec_microarcsec <= ? "
        "ORDER BY received_at, id",
        (
            vd.format_datetime(received - window),
            vd.format_datetime(received + window),
            dec - radius_uas,
            dec + radius_uas,
        ),
    )
    ra_deg = int(values["ra_microarcsec"]) / MICROARCSEC_PER_DEGREE
    dec_deg = dec / MICROARCSEC_PER_DEGREE
    for candidate in candidates:
        separation_arcsec = (
            angular_separation_degrees(
                ra_deg,
                dec_deg,
                int(candidate["ra_microarcsec"]) / MICROARCSEC_PER_DEGREE,
                int(candidate["dec_microarcsec"]) / MICROARCSEC_PER_DEGREE,
            )
            * 3600
        )
        if separation_arcsec <= int(stream["dedupe_radius_arcsec"]):
            return int(candidate["id"]), "position"
    return None


def _packet_row(store: Store, packet_id: int) -> Row:
    return enrich_packet(fetch_by_id(store, "alert_packets", packet_id, "alert_packet"))


def _promote_row(store: Store, actor: str, stream: Row, packet: Row, transient_code: str) -> Row:
    """Create the transient and link the packet, in this transaction."""
    classification = str(packet["classification"])
    transients.create_transient(
        store,
        actor=actor,
        code=transient_code,
        source=_SOURCE_MAP.get(str(stream["source"]), "other"),
        discovered_at=str(packet["received_at"]),
        position=SkyPosition(
            ra_microarcsec=int(packet["ra_microarcsec"]),
            dec_microarcsec=int(packet["dec_microarcsec"]),
        ),
        magnitude_milli=packet["magnitude_milli"],
        classification=classification
        if classification in ve.TRANSIENT_CLASSIFICATIONS
        else "other",
        notes=(
            f"promoted from alert packet {packet['id']} on stream "
            f"{packet['stream_code']} external {packet['external_id']}"
        ),
    )
    update_row(
        store, "alert_packets", int(packet["id"]), status="promoted", transient_code=transient_code
    )
    store.audit_action(
        actor, "alert_packet.promote", str(packet["id"]), transient_code=transient_code
    )
    return _packet_row(store, int(packet["id"]))


def record_packet(
    store: Store,
    *,
    actor: str,
    stream_code: str,
    external_id: str,
    received_at: str,
    position: SkyPosition,
    magnitude: str | int | None = None,
    magnitude_milli: int | None = None,
    classification: str = "",
    score_bps: int = 0,
    payload: str = "",
    notes: str = "",
) -> Row:
    """Record one packet: dedupe, triage preview, auto-promote if declared."""
    actor = vt.require_actor(actor)
    stream_code = vt.require_code(stream_code, "stream_code")
    values: dict[str, object] = {
        "stream_code": stream_code,
        "external_id": vt.require_text(
            external_id, "external_id", max_length=vm.MAX_EXTERNAL_ID_CHARS
        ),
        "received_at": _exact_instant(received_at, "received_at"),
        **resolve_sky_position(position),
        "magnitude_milli": (
            None
            if magnitude is None and magnitude_milli is None
            else parse_magnitude(magnitude, magnitude_milli)
        ),
        "classification": vt.optional_text(
            classification, "classification", max_length=vm.MAX_CLASSIFICATION_CHARS
        ),
        "score_bps": vn.require_int(
            score_bps, "score_bps", minimum=vm.MIN_SCORE_BPS, maximum=vm.MAX_SCORE_BPS
        ),
        "notes": vt.optional_text(notes, "notes"),
    }
    raw_payload = payload or json.dumps(
        {key: values[key] for key in ("external_id", "received_at", "classification", "score_bps")},
        sort_keys=True,
    )
    if not isinstance(raw_payload, str):
        raise refuse("invalid_payload", "payload must be text")
    encoded = raw_payload.encode("utf-8")
    values.update(
        payload_sha256=hashlib.sha256(encoded).hexdigest(),
        payload_truncated=raw_payload[: vm.MAX_PAYLOAD_STORED_CHARS],
        payload_bytes=len(encoded),
        payload_was_truncated=int(len(raw_payload) > vm.MAX_PAYLOAD_STORED_CHARS),
    )
    with store.transaction():
        stream = store.fetch("alert_streams", stream_code, "alert_stream")
        if stream["status"] != "active":
            raise state(
                "alert_stream_not_active",
                f"alert stream {stream_code} is {stream['status']}; it takes no packets",
            )
        duplicate = _duplicate_of(store, stream, values)
        reasons = evaluate_rules(stream, values)
        if duplicate is not None:
            status = "duplicate"
            values.update(duplicate_of_id=duplicate[0], duplicate_kind=duplicate[1])
        elif stream["auto_promote"]:
            status = "rejected" if reasons else "new"
        else:
            status = "new"
        values.update(status=status, triage_reasons=",".join(reasons))
        row = insert_audited_row(
            store,
            "alert_packets",
            values,
            actor,
            "alert_packet.record",
            stream=stream_code,
            external_id=values["external_id"],
            status=status,
        )
        if duplicate is None and stream["auto_promote"] and not reasons:
            return _promote_row(store, actor, stream, row, f"alert-{row['id']}")
        return enrich_packet(row)


def get_packet(store: Store, packet_id: int) -> Row:
    """One packet by id."""
    return enrich_packet(
        fetch_by_id(store, "alert_packets", vn.require_id(packet_id, "id"), "alert_packet")
    )


list_packets = child_lister(
    "alert_packets",
    "received_at, id",
    (
        ("stream_code", None),
        ("status", vm.PACKET_STATUSES),
        ("classification", "text100"),
        ("transient_code", None),
    ),
    parent=("stream_code", "alert_streams", "alert_stream"),
    enrich=enrich_packet,
)


def _live_packet(store: Store, packet_id: int) -> tuple[Row, Row]:
    """The packet and its stream, refusing terminal packet states."""
    packet = fetch_by_id(store, "alert_packets", vn.require_id(packet_id, "id"), "alert_packet")
    stream = store.fetch("alert_streams", str(packet["stream_code"]), "alert_stream")
    return packet, stream


def triage_packet(store: Store, *, actor: str, packet_id: int) -> dict[str, object]:
    """Apply the stream's current rules to one new packet, audited.

    Passing moves the packet to ``triaged``; failing rejects it
    with the reason codes stored. The payload's ``ok`` is the
    pass flag, so the CLI exits 1 on a rejection while still
    printing the full decision.
    """
    actor = vt.require_actor(actor)
    with store.transaction():
        packet, stream = _live_packet(store, packet_id)
        if packet["status"] != "new":
            raise state(
                "alert_packet_not_new",
                f"alert packet {packet_id} is {packet['status']}; only new packets triage",
            )
        reasons = evaluate_rules(stream, packet)
        status = "rejected" if reasons else "triaged"
        update_row(
            store,
            "alert_packets",
            int(packet["id"]),
            status=status,
            triage_reasons=",".join(reasons),
        )
        store.audit_action(
            actor, "alert_packet.triage", str(packet["id"]), status=status, reasons=reasons
        )
        row = _packet_row(store, int(packet["id"]))
        return {"ok": not reasons, "packet": row, "reasons": reasons}


def promote_packet(store: Store, *, actor: str, packet_id: int, transient_code: str) -> Row:
    """Promote one new/triaged packet to a transient event, transactionally.

    Rules are re-evaluated at promotion: a packet the current
    rules refuse is not promoted by hand-waving, and its status
    is left untouched so the operator can fix the rules or the
    packet's stream declaration first.
    """
    actor = vt.require_actor(actor)
    transient_code = vt.require_code(transient_code, "transient_code")
    with store.transaction():
        packet, stream = _live_packet(store, packet_id)
        if packet["status"] not in ("new", "triaged"):
            raise state(
                "alert_packet_not_promotable",
                f"alert packet {packet_id} is {packet['status']}; it cannot be promoted",
            )
        reasons = evaluate_rules(stream, packet)
        if reasons:
            raise state(
                "alert_filter_failed",
                f"alert packet {packet_id} fails stream rules: {', '.join(reasons)}",
            )
        update_row(store, "alert_packets", int(packet["id"]), triage_reasons="")
        packet = fetch_by_id(store, "alert_packets", int(packet["id"]), "alert_packet")
        return _promote_row(store, actor, stream, packet, transient_code)


def reject_packet(store: Store, *, actor: str, packet_id: int, reason: str = "") -> Row:
    """Reject one new/triaged packet by operator decision, audited."""
    actor = vt.require_actor(actor)
    note = vt.optional_text(reason, "reason", max_length=500)
    with store.transaction():
        packet, _stream = _live_packet(store, packet_id)
        if packet["status"] not in ("new", "triaged"):
            raise state(
                "alert_packet_not_rejectable",
                f"alert packet {packet_id} is {packet['status']}; it cannot be rejected",
            )
        reasons = [vm.REASON_MANUAL_REJECTION]
        existing = str(packet["triage_reasons"])
        if existing:
            reasons = [*existing.split(","), vm.REASON_MANUAL_REJECTION]
        changes: dict[str, object] = {"status": "rejected", "triage_reasons": ",".join(reasons)}
        if note:
            changes["notes"] = note
        update_row(store, "alert_packets", int(packet["id"]), changes)
        store.audit_action(actor, "alert_packet.reject", str(packet["id"]), reason=note)
        return _packet_row(store, int(packet["id"]))
