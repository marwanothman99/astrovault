"""Network links, health checks, and SLA reporting.

Bandwidth and throughput are whole megabits per second, latency is
milli-milliseconds, and packet loss is basis points — exact integers.
A check records the checker's own ok/failed verdict beside the
measurements; SLA availability is floored basis points of ok over
total checks in range (2 of 3 is 6666 bps, never rounded up), and a
link with no checks in range reports null availability and fails the
report rather than claiming a perfect score on no evidence.

Transfer estimates live in :mod:`astrovault.network_transfer`."""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_facilities as vf
from astrovault.errors import refuse
from astrovault.facility_common import parse_at, record_reading, report_range
from astrovault.registry_common import page_bounds
from astrovault.registry_shapes import child_lister, entity_shapes, inserter
from astrovault.store import Row, Store

_insert = inserter("network_links", "network_link")


def create_network_link(
    store: Store,
    *,
    actor: str,
    code: str,
    site_code: str,
    provider: str,
    bandwidth_mbps: int,
    notes: str = "",
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    site_code = vt.require_code(site_code, "site_code")
    values: dict[str, object] = {
        "code": code,
        "site_code": site_code,
        "provider": vt.require_text(provider, "provider", max_length=200),
        "bandwidth_mbps": vn.require_int(
            bandwidth_mbps,
            "bandwidth_mbps",
            minimum=1,
            maximum=vf.NETWORK_MAX_BANDWIDTH_MBPS,
        ),
        "status": "operational",
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        store.fetch("sites", site_code, "site")
        return _insert(store, values, actor, site=site_code)


get_network_link, list_network_links, set_network_link_status = entity_shapes(
    "network_links",
    "network_link",
    vf.FACILITY_STATUSES,
    vf.FACILITY_TRANSITIONS,
    ("code", "provider"),
    filters=(("site_code", None),),
)


def _enrich_check(row: Row) -> Row:
    row["ok"] = bool(row["ok"])
    return row


def record_link_check(
    store: Store,
    *,
    actor: str,
    network_link_code: str,
    checked_at: str,
    ok: bool,
    latency_milli_ms: int,
    packet_loss_bps: int,
    throughput_mbps: int,
    notes: str = "",
) -> Row:
    actor = vt.require_actor(actor)
    network_link_code = vt.require_code(network_link_code, "network_link_code")
    if not isinstance(ok, bool):
        raise refuse("invalid_flag", "ok must be true or false")
    at = parse_at(checked_at, "checked_at")
    row = record_reading(
        store,
        actor=actor,
        table="link_checks",
        label="link_check",
        parent_table="network_links",
        parent_label="network_link",
        parent_column="network_link_code",
        parent_code=network_link_code,
        at_column="checked_at",
        at=at,
        values={
            "ok": 1 if ok else 0,
            "latency_milli_ms": vn.require_int(
                latency_milli_ms,
                "latency_milli_ms",
                minimum=0,
                maximum=vf.NETWORK_MAX_LATENCY_MILLI_MS,
            ),
            "packet_loss_bps": vn.require_int(
                packet_loss_bps, "packet_loss_bps", minimum=0, maximum=10_000
            ),
            "throughput_mbps": vn.require_int(
                throughput_mbps,
                "throughput_mbps",
                minimum=0,
                maximum=vf.NETWORK_MAX_BANDWIDTH_MBPS,
            ),
            "notes": vt.optional_text(notes, "notes"),
        },
        audit_action="network.check",
    )
    return _enrich_check(row)


list_link_checks = child_lister(
    "link_checks",
    "checked_at DESC, id DESC",
    (("network_link_code", None),),
    parent=("network_link_code", "network_links", "network_link"),
    enrich=_enrich_check,
)


def network_sla_rows(
    store: Store,
    *,
    site_code: str | None,
    from_ts: str | None,
    to_ts_exclusive: str | None,
) -> list[Row]:
    """Per-link check aggregates over a range, set-based.

    Shared by the SLA report and facility readiness (which supplies a
    trailing window). Availability is floored bps, null on no checks.
    """
    rows = store.query(
        "SELECT l.code AS network_link_code, l.site_code, l.provider, l.status, "
        "l.bandwidth_mbps, COUNT(c.id) AS checks, "
        "COALESCE(SUM(c.ok), 0) AS ok_checks, "
        "SUM(c.latency_milli_ms) AS latency_sum, "
        "MAX(c.packet_loss_bps) AS max_packet_loss_bps, "
        "SUM(c.throughput_mbps) AS throughput_sum, "
        "MAX(c.checked_at) AS last_checked_at "
        "FROM network_links l LEFT JOIN link_checks c "
        "ON c.network_link_code = l.code "
        "AND (:from_ts IS NULL OR c.checked_at >= :from_ts) "
        "AND (:to_ts IS NULL OR c.checked_at < :to_ts) "
        "WHERE (:site_code IS NULL OR l.site_code = :site_code) "
        "GROUP BY l.code, l.site_code, l.provider, l.status, l.bandwidth_mbps "
        "ORDER BY l.code",
        {"site_code": site_code, "from_ts": from_ts, "to_ts": to_ts_exclusive},
    )
    for row in rows:
        checks = int(row["checks"])
        row["availability_bps"] = vn.share_bps(int(row["ok_checks"]), checks) if checks else None
        row["mean_latency_milli_ms"] = (
            vn.round_half_even_div(int(row["latency_sum"]), checks) if checks else None
        )
        row["mean_throughput_mbps"] = (
            vn.round_half_even_div(int(row["throughput_sum"]), checks) if checks else None
        )
        del row["latency_sum"], row["throughput_sum"]
    return rows


def network_sla_report(
    store: Store,
    *,
    site_code: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    target_bps: int = vf.NETWORK_DEFAULT_SLA_TARGET_BPS,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """SLA availability per link; partial (exit 1) below target."""
    site_code = vt.optional_code(site_code, "site_code")
    if site_code is not None:
        store.fetch("sites", site_code, "site")
    target = vn.require_int(target_bps, "target_bps", minimum=0, maximum=10_000)
    window = report_range(from_date, to_date)
    limit, offset = page_bounds(limit, offset)
    rows = network_sla_rows(
        store,
        site_code=site_code,
        from_ts=window.from_ts,
        to_ts_exclusive=window.to_ts_exclusive,
    )
    for row in rows:
        availability = row["availability_bps"]
        row["meets_target"] = availability is not None and int(availability) >= target
    failing = [row for row in rows if not row["meets_target"]]
    return {
        "ok": not failing,
        "site_code": site_code,
        **window.filters(),
        "target_bps": target,
        "links": len(rows),
        "below_target_count": len(failing),
        "below_target_links": [str(row["network_link_code"]) for row in failing],
        "records": rows[offset : offset + limit],
        "total": len(rows),
    }
