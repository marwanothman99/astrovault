"""Migration data, version 17: facilities.

Enclosures (domes and peers) belong to a site and optionally one
telescope there; their shutter state and active fault derive from the
append-only ``enclosure_events`` log, so no stored column can disagree
with the events operators recorded. Power, cooling, and network systems
are code-keyed registries with id-keyed reading/check children; every
quantity is an exact integer in its declared unit (watts, tenths,
milli-hertz, megabits, milli-milliseconds, basis points). Cooling
systems scope to exactly one of a site or an instrument (a CHECK keeps
the pair honest). Outages are code-keyed with a stored
``ongoing``/``ended`` status kept consistent with ``ended_at`` by CHECK,
and their affected power systems are a join table so the set is
queryable, never a comma-joined string. Append-only: released
migrations are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

_STATUSES = "'operational', 'maintenance', 'fault', 'decommissioned'"
_TAIL = "notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL"


def _facility_table(name: str, columns: str, checks: str) -> str:
    """One code-keyed facility registry table with the shared tail."""
    return f"CREATE TABLE {name} (code TEXT PRIMARY KEY, {columns}, {_TAIL}, {checks})"


def _child_table(name: str, columns: str, checks: str) -> str:
    """One id-keyed reading/event/check table with the shared tail."""
    return (
        f"CREATE TABLE {name} (id INTEGER PRIMARY KEY AUTOINCREMENT, {columns}, {_TAIL}, {checks})"
    )


FACILITY_MIGRATIONS: tuple[Migration, ...] = (
    (
        17,
        (
            _facility_table(
                "enclosures",
                "site_code TEXT NOT NULL REFERENCES sites(code), "
                "telescope_code TEXT REFERENCES telescopes(code), "
                "kind TEXT NOT NULL, "
                "status TEXT NOT NULL DEFAULT 'operational', "
                "slew_rate_milli_deg_per_sec INTEGER NOT NULL",
                "CHECK (kind IN ('dome', 'roll-off', 'clamshell', 'open-air')), "
                f"CHECK (status IN ({_STATUSES})), "
                "CHECK (slew_rate_milli_deg_per_sec BETWEEN 0 AND 5000), "
                "CHECK (kind = 'open-air' OR slew_rate_milli_deg_per_sec >= 1)",
            ),
            "CREATE INDEX enclosures_site_idx ON enclosures(site_code, status, code)",
            "CREATE INDEX enclosures_telescope_idx ON enclosures(telescope_code, code)",
            _child_table(
                "enclosure_events",
                "enclosure_code TEXT NOT NULL REFERENCES enclosures(code), "
                "event TEXT NOT NULL, occurred_at TEXT NOT NULL, "
                "azimuth_milli_deg INTEGER, actor TEXT NOT NULL, "
                "reason TEXT NOT NULL DEFAULT ''",
                "CHECK (event IN ('open', 'close', 'rotate', 'fault', 'cleared')), "
                "CHECK (azimuth_milli_deg IS NULL "
                "OR azimuth_milli_deg BETWEEN 0 AND 359999), "
                "CHECK (event != 'rotate' OR azimuth_milli_deg IS NOT NULL), "
                "CHECK (event NOT IN ('fault', 'cleared') OR reason != '')",
            ),
            "CREATE INDEX enclosure_events_enclosure_idx "
            "ON enclosure_events(enclosure_code, occurred_at, id)",
            _facility_table(
                "power_systems",
                "site_code TEXT NOT NULL REFERENCES sites(code), "
                "kind TEXT NOT NULL, capacity_watts INTEGER NOT NULL, "
                "status TEXT NOT NULL DEFAULT 'operational'",
                "CHECK (kind IN ('grid', 'generator', 'ups', 'solar', 'battery')), "
                f"CHECK (status IN ({_STATUSES})), "
                "CHECK (capacity_watts BETWEEN 1 AND 1000000000)",
            ),
            "CREATE INDEX power_systems_site_idx ON power_systems(site_code, status, code)",
            _child_table(
                "power_readings",
                "power_system_code TEXT NOT NULL REFERENCES power_systems(code), "
                "recorded_at TEXT NOT NULL, load_watts INTEGER NOT NULL, "
                "voltage_tenths INTEGER NOT NULL, "
                "frequency_milli_hz INTEGER NOT NULL",
                "UNIQUE (power_system_code, recorded_at), "
                "CHECK (load_watts BETWEEN 0 AND 2000000000), "
                "CHECK (voltage_tenths BETWEEN 0 AND 1000000), "
                "CHECK (frequency_milli_hz BETWEEN 0 AND 1000000)",
            ),
            "CREATE INDEX power_readings_system_idx "
            "ON power_readings(power_system_code, recorded_at, id)",
            _facility_table(
                "outage_events",
                "site_code TEXT NOT NULL REFERENCES sites(code), "
                "status TEXT NOT NULL DEFAULT 'ongoing', "
                "started_at TEXT NOT NULL, ended_at TEXT, cause TEXT NOT NULL",
                "CHECK (status IN ('ongoing', 'ended')), "
                "CHECK ((status = 'ended') = (ended_at IS NOT NULL)), "
                "CHECK (ended_at IS NULL OR ended_at > started_at), "
                "CHECK (cause IN ('grid-failure', 'equipment-fault', 'weather', "
                "'planned-maintenance', 'unknown', 'other'))",
            ),
            "CREATE INDEX outage_events_site_idx "
            "ON outage_events(site_code, status, started_at, code)",
            "CREATE TABLE outage_affected_systems ("
            "outage_code TEXT NOT NULL REFERENCES outage_events(code), "
            "power_system_code TEXT NOT NULL REFERENCES power_systems(code), "
            "PRIMARY KEY (outage_code, power_system_code))",
            "CREATE INDEX outage_affected_system_idx "
            "ON outage_affected_systems(power_system_code, outage_code)",
            _facility_table(
                "cooling_systems",
                "site_code TEXT REFERENCES sites(code), "
                "instrument_code TEXT REFERENCES instruments(code), "
                "kind TEXT NOT NULL, setpoint_tenths_c INTEGER NOT NULL, "
                "tolerance_tenths_c INTEGER NOT NULL DEFAULT 10, "
                "status TEXT NOT NULL DEFAULT 'operational'",
                "CHECK ((site_code IS NULL) != (instrument_code IS NULL)), "
                "CHECK (kind IN ('cryocooler', 'chiller', 'hvac', "
                "'liquid-nitrogen', 'other')), "
                f"CHECK (status IN ({_STATUSES})), "
                "CHECK (setpoint_tenths_c BETWEEN -3000 AND 600), "
                "CHECK (tolerance_tenths_c BETWEEN 0 AND 1000)",
            ),
            "CREATE INDEX cooling_systems_site_idx ON cooling_systems(site_code, status, code)",
            "CREATE INDEX cooling_systems_instrument_idx "
            "ON cooling_systems(instrument_code, code)",
            _child_table(
                "cooling_readings",
                "cooling_system_code TEXT NOT NULL REFERENCES cooling_systems(code), "
                "recorded_at TEXT NOT NULL, temperature_tenths_c INTEGER NOT NULL",
                "UNIQUE (cooling_system_code, recorded_at), "
                "CHECK (temperature_tenths_c BETWEEN -3000 AND 600)",
            ),
            "CREATE INDEX cooling_readings_system_idx "
            "ON cooling_readings(cooling_system_code, recorded_at, id)",
            _facility_table(
                "network_links",
                "site_code TEXT NOT NULL REFERENCES sites(code), "
                "provider TEXT NOT NULL, bandwidth_mbps INTEGER NOT NULL, "
                "status TEXT NOT NULL DEFAULT 'operational'",
                f"CHECK (status IN ({_STATUSES})), " "CHECK (bandwidth_mbps BETWEEN 1 AND 1000000)",
            ),
            "CREATE INDEX network_links_site_idx ON network_links(site_code, status, code)",
            _child_table(
                "link_checks",
                "network_link_code TEXT NOT NULL REFERENCES network_links(code), "
                "checked_at TEXT NOT NULL, ok INTEGER NOT NULL, "
                "latency_milli_ms INTEGER NOT NULL, "
                "packet_loss_bps INTEGER NOT NULL, "
                "throughput_mbps INTEGER NOT NULL",
                "UNIQUE (network_link_code, checked_at), "
                "CHECK (ok IN (0, 1)), "
                "CHECK (latency_milli_ms BETWEEN 0 AND 60000000), "
                "CHECK (packet_loss_bps BETWEEN 0 AND 10000), "
                "CHECK (throughput_mbps BETWEEN 0 AND 1000000)",
            ),
            "CREATE INDEX link_checks_link_idx "
            "ON link_checks(network_link_code, checked_at, id)",
        ),
    ),
)
