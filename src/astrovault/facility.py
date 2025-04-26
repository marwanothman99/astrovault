"""Facility readiness: one composite go/no-go per site.

Readiness answers "could this site observe now?" from the facility
record: enclosures operational and fault-free, no engaged interlock
covering the site or its telescopes/instruments, conditions safe,
power systems operational with headroom on their latest readings,
cooling within tolerance on its latest readings, and network links
meeting their SLA over the trailing window. Every blocking problem is
a named reason; lesser problems (a redundant system in maintenance, no
cooling or network configured) are warnings. ``ready`` is exactly
"no reasons", and the CLI exits 1 while a site is not ready with the
full report printed. Unlike run starts, unknown conditions block
readiness: a go/no-go answer must not guess.

Reason catalogue (blocking): ``site_not_active:<status>``,
``no_enclosure``, ``enclosure_fault:<code>``,
``enclosure_not_operational:<code>``,
``enclosure_state_unknown:<code>``, ``interlock_engaged:<code>``,
``conditions_unsafe`` / ``conditions_unknown``,
``no_operational_power``, ``power_fault:<code>``,
``power_reading_missing:<code>``, ``power_overloaded:<code>``,
``cooling_fault:<code>``, ``cooling_reading_missing:<code>``,
``cooling_out_of_band:<code>``, ``network_fault:<code>``,
``network_no_checks:<code>``, ``network_below_sla:<code>``, and
``outage_ongoing``. Warning catalogue (non-blocking):
``enclosure_decommissioned:<code>``, ``power_maintenance:<code>``,
``cooling_maintenance:<code>``, ``cooling_not_configured``,
``network_maintenance:<code>``, and ``network_not_configured``.
Codes are stable strings operators can alert on; the structured
sections beside them carry the underlying rows and measurements.
"""

from __future__ import annotations

from datetime import timedelta

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_facilities as vfac
from astrovault.cooling import cooling_latest_rows
from astrovault.enclosures import enclosure_rows
from astrovault.facility_common import optional_at
from astrovault.network import network_sla_rows
from astrovault.power import power_load_rows
from astrovault.site_thresholds import evaluate_conditions
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime, utc_now

# Trailing SLA window for readiness, in days before the instant.
_SLA_WINDOW_DAYS = 30


def _interlock_reasons(store: Store, site_code: str) -> tuple[list[str], list[Row]]:
    rows = store.query(
        "SELECT i.code, i.scope_type, i.scope_code, i.interlock_type, i.reason "
        "FROM safety_interlocks i WHERE i.status = 'engaged' AND ("
        "(i.scope_type = 'site' AND i.scope_code = ?) "
        "OR (i.scope_type = 'telescope' AND i.scope_code IN "
        "(SELECT code FROM telescopes WHERE site_code = ?)) "
        "OR (i.scope_type = 'instrument' AND i.scope_code IN "
        "(SELECT ins.code FROM instruments ins "
        "JOIN telescopes t ON t.code = ins.telescope_code "
        "WHERE t.site_code = ?))) ORDER BY i.engaged_at, i.code",
        (site_code, site_code, site_code),
    )
    return [f"interlock_engaged:{row['code']}" for row in rows], rows


def _enclosure_section(
    store: Store, site_code: str, reasons: list[str], warnings: list[str]
) -> list[Row]:
    rows = enclosure_rows(store, site_code)
    if not rows:
        reasons.append("no_enclosure")
    for row in rows:
        if row["status"] == "fault" or row["fault_active"]:
            reasons.append(f"enclosure_fault:{row['code']}")
        elif row["status"] == "decommissioned":
            warnings.append(f"enclosure_decommissioned:{row['code']}")
        elif row["status"] != "operational":
            reasons.append(f"enclosure_not_operational:{row['code']}")
        if row["shutter_state"] == "unknown":
            reasons.append(f"enclosure_state_unknown:{row['code']}")
    return rows


def _live_systems(
    rows: list[Row],
    code_key: str,
    noun: str,
    reasons: list[str],
    warnings: list[str],
) -> tuple[list[Row], list[Row]]:
    """Split live systems from decommissioned; judge fault/maintenance.

    A faulted system blocks readiness, a maintained one only warns
    (redundancy may cover it), and decommissioned systems are ignored.
    Returns (live, operational) so each section then judges only the
    operational systems' readings.
    """
    live = [row for row in rows if row["status"] != "decommissioned"]
    for row in live:
        if row["status"] == "fault":
            reasons.append(f"{noun}_fault:{row[code_key]}")
        elif row["status"] == "maintenance":
            warnings.append(f"{noun}_maintenance:{row[code_key]}")
    return live, [row for row in live if row["status"] == "operational"]


def _power_section(
    store: Store, site_code: str, at: str, reasons: list[str], warnings: list[str]
) -> dict[str, object]:
    rows = power_load_rows(store, site_code=site_code, at=at)
    _live, operational = _live_systems(rows, "power_system_code", "power", reasons, warnings)
    if not operational:
        reasons.append("no_operational_power")
    for row in operational:
        if row["load_watts"] is None:
            reasons.append(f"power_reading_missing:{row['power_system_code']}")
        elif row["overloaded"]:
            reasons.append(f"power_overloaded:{row['power_system_code']}")
    return {
        "systems": rows,
        "total_capacity_watts": sum(int(row["capacity_watts"]) for row in operational),
        "total_load_watts": sum(
            int(row["load_watts"]) for row in operational if row["load_watts"] is not None
        ),
        "headroom_watts": sum(
            int(row["headroom_watts"]) for row in operational if row["headroom_watts"] is not None
        ),
    }


def _cooling_section(
    store: Store, site_code: str, at: str, reasons: list[str], warnings: list[str]
) -> list[Row]:
    mounted = {
        str(row["code"])
        for row in store.query(
            "SELECT ins.code FROM instruments ins "
            "JOIN telescopes t ON t.code = ins.telescope_code WHERE t.site_code = ?",
            (site_code,),
        )
    }
    rows = [
        row
        for row in cooling_latest_rows(store, at=at)
        if row["site_code"] == site_code or row["instrument_code"] in mounted
    ]
    live, operational = _live_systems(rows, "cooling_system_code", "cooling", reasons, warnings)
    if not live:
        warnings.append("cooling_not_configured")
    for row in operational:
        code = row["cooling_system_code"]
        if row["temperature_tenths_c"] is None:
            reasons.append(f"cooling_reading_missing:{code}")
        elif row["out_of_band"]:
            reasons.append(f"cooling_out_of_band:{code}")
    return rows


def _network_section(
    store: Store,
    site_code: str,
    at: str,
    target_bps: int,
    reasons: list[str],
    warnings: list[str],
) -> list[Row]:
    start = parse_datetime(at, "at") - timedelta(days=_SLA_WINDOW_DAYS)
    rows = network_sla_rows(
        store,
        site_code=site_code,
        from_ts=format_datetime(start),
        to_ts_exclusive=format_datetime(parse_datetime(at, "at") + timedelta(minutes=1)),
    )
    live, operational = _live_systems(rows, "network_link_code", "network", reasons, warnings)
    if not live:
        warnings.append("network_not_configured")
    for row in operational:
        code = row["network_link_code"]
        if row["availability_bps"] is None:
            reasons.append(f"network_no_checks:{code}")
        elif int(row["availability_bps"]) < target_bps:
            reasons.append(f"network_below_sla:{code}")
    return rows


def facility_readiness(
    store: Store,
    *,
    site_code: str,
    at: str | None = None,
    sla_target_bps: int = vfac.NETWORK_DEFAULT_SLA_TARGET_BPS,
) -> dict[str, object]:
    """Composite readiness for one site; ``ready`` means no reasons."""
    site_code = vt.require_code(site_code, "site_code")
    site = store.fetch("sites", site_code, "site")
    moment = optional_at(at) or format_datetime(utc_now())
    target = vn.require_int(sla_target_bps, "sla_target_bps", minimum=0, maximum=10_000)
    reasons: list[str] = []
    warnings: list[str] = []
    if site["status"] != "active":
        reasons.append(f"site_not_active:{site['status']}")
    enclosures = _enclosure_section(store, site_code, reasons, warnings)
    interlock_reasons, interlocks = _interlock_reasons(store, site_code)
    reasons.extend(interlock_reasons)
    conditions = evaluate_conditions(store, site_code, at=moment)
    if conditions["status"] != "safe":
        reasons.append(f"conditions_{conditions['status']}")
    power = _power_section(store, site_code, moment, reasons, warnings)
    cooling = _cooling_section(store, site_code, moment, reasons, warnings)
    network = _network_section(store, site_code, moment, target, reasons, warnings)
    ongoing = store.query_one(
        "SELECT COUNT(*) AS n FROM outage_events " "WHERE site_code = ? AND status = 'ongoing'",
        (site_code,),
    )
    assert ongoing is not None  # noqa: S101 - aggregate always returns a row
    if int(ongoing["n"]):
        reasons.append("outage_ongoing")
    return {
        "site_code": site_code,
        "site_status": site["status"],
        "at": moment,
        "ready": not reasons,
        "reasons": reasons,
        "warnings": warnings,
        "enclosures": enclosures,
        "engaged_interlocks": interlocks,
        "conditions": {
            "status": conditions["status"],
            "safe": conditions["safe"],
            "reason": conditions["reason"],
            "age_minutes": conditions["age_minutes"],
            "breaches": conditions["breaches"],
        },
        "power": power,
        "cooling": cooling,
        "network": network,
        "network_sla_target_bps": target,
        "network_sla_window_days": _SLA_WINDOW_DAYS,
        "ongoing_outages": int(ongoing["n"]),
    }


def facility_report(
    store: Store,
    *,
    at: str | None = None,
    sla_target_bps: int = vfac.NETWORK_DEFAULT_SLA_TARGET_BPS,
) -> dict[str, object]:
    """Readiness for every site; partial (exit 1) while any unready."""
    sites = store.query("SELECT code FROM sites ORDER BY code")
    reports = [
        facility_readiness(store, site_code=str(row["code"]), at=at, sla_target_bps=sla_target_bps)
        for row in sites
    ]
    unready = [str(report["site_code"]) for report in reports if not report["ready"]]
    return {
        "ok": not unready,
        "sites": len(reports),
        "ready_sites": len(reports) - len(unready),
        "unready_sites": unready,
        "records": reports,
    }


def facility_counts(store: Store) -> dict[str, int]:
    """Headline facility figures, shared by metrics and health.

    Latest-reading judgements (overloaded power, out-of-band cooling)
    reuse the same window ranking as the reports, in one query.
    """
    row = store.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM enclosures WHERE status = 'operational') "
        "AS operational_enclosures, "
        "(SELECT COUNT(*) FROM enclosures WHERE status = 'fault') AS fault_enclosures, "
        "(SELECT COUNT(*) FROM enclosure_events e WHERE e.event = 'open' AND NOT EXISTS "
        "(SELECT 1 FROM enclosure_events later WHERE later.enclosure_code = e.enclosure_code "
        "AND later.event IN ('open', 'close') "
        "AND (later.occurred_at, later.id) > (e.occurred_at, e.id))) AS open_enclosures, "
        "(SELECT COUNT(*) FROM power_systems WHERE status = 'operational') "
        "AS operational_power_systems, "
        "(SELECT COUNT(*) FROM (SELECT p.capacity_watts, r.load_watts, "
        "ROW_NUMBER() OVER (PARTITION BY r.power_system_code "
        "ORDER BY r.recorded_at DESC, r.id DESC) AS rank "
        "FROM power_readings r JOIN power_systems p ON p.code = r.power_system_code) "
        "WHERE rank = 1 AND load_watts > capacity_watts) AS overloaded_power_systems, "
        "(SELECT COUNT(*) FROM outage_events WHERE status = 'ongoing') AS ongoing_outages, "
        "(SELECT COUNT(*) FROM cooling_systems WHERE status = 'operational') "
        "AS operational_cooling_systems, "
        "(SELECT COUNT(*) FROM (SELECT c.setpoint_tenths_c, c.tolerance_tenths_c, "
        "r.temperature_tenths_c, ROW_NUMBER() OVER (PARTITION BY r.cooling_system_code "
        "ORDER BY r.recorded_at DESC, r.id DESC) AS rank "
        "FROM cooling_readings r JOIN cooling_systems c ON c.code = r.cooling_system_code) "
        "WHERE rank = 1 AND ABS(temperature_tenths_c - setpoint_tenths_c) "
        "> tolerance_tenths_c) AS cooling_out_of_band, "
        "(SELECT COUNT(*) FROM network_links WHERE status = 'operational') "
        "AS operational_network_links, "
        "(SELECT COUNT(*) FROM network_links WHERE status = 'fault') AS fault_network_links"
    )
    return {key: int(value) for key, value in (row or {}).items()}
