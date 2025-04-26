"""Declared vocabularies: facilities (enclosures, power, cooling, network).

Exact integer units throughout: slew rate in milli-degrees per second,
azimuth in milli-degrees, power capacity and load in whole watts,
voltage in tenths of a volt, frequency in milli-hertz, cooling setpoint
and readings in tenths of a degree Celsius, link bandwidth and
throughput in whole megabits per second, latency in milli-milliseconds,
and packet loss in basis points. Shares (load, availability) are floored
basis points, so a share never rounds up into a threshold it has not
reached; transfer times are ceiling seconds, so an estimate never
promises a transfer finishes sooner than the arithmetic allows.

An enclosure's shutter state is derived from its event log, never
stored: the latest ``open``/``close`` event decides, ``unknown`` before
either, and an active fault is a ``fault`` event with no later
``cleared``. Opening is gated on safety interlocks and conditions;
closing is never gated. Facility systems share one status lifecycle;
``decommissioned`` is terminal and refuses new readings and events
(except an enclosure ``close``, which is always allowed).
"""

from __future__ import annotations

FACILITY_STATUSES = ("operational", "maintenance", "fault", "decommissioned")
FACILITY_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "operational": ("maintenance", "fault", "decommissioned"),
    "maintenance": ("operational", "fault", "decommissioned"),
    "fault": ("operational", "maintenance", "decommissioned"),
    "decommissioned": (),
}

ENCLOSURE_KINDS = ("dome", "roll-off", "clamshell", "open-air")
# Open-air enclosures have no shutter to move: open/close/rotate refuse.
ENCLOSURE_SHUTTER_KINDS = ("dome", "roll-off", "clamshell")
ENCLOSURE_EVENTS = ("open", "close", "rotate", "fault", "cleared")
# Slew rate bounds in milli-degrees per second (5 degrees/s is brisk).
ENCLOSURE_MAX_SLEW_MILLI_DEG_PER_SEC = 5000
AZIMUTH_MAX_MILLI_DEG = 359_999

POWER_KINDS = ("grid", "generator", "ups", "solar", "battery")
POWER_MAX_CAPACITY_WATTS = 1_000_000_000
POWER_MAX_LOAD_WATTS = 2_000_000_000
# Voltage tenths (0..100 kV) and frequency milli-hertz (0..1000 Hz).
POWER_MAX_VOLTAGE_TENTHS = 1_000_000
POWER_MAX_FREQUENCY_MILLI_HZ = 1_000_000

OUTAGE_CAUSES = (
    "grid-failure",
    "equipment-fault",
    "weather",
    "planned-maintenance",
    "unknown",
    "other",
)
OUTAGE_STATUSES = ("ongoing", "ended")

COOLING_KINDS = ("cryocooler", "chiller", "hvac", "liquid-nitrogen", "other")
# Setpoint/reading tenths of a degree Celsius: -300.0 (cryogenic) to 60.0.
COOLING_MIN_TENTHS_C = -3000
COOLING_MAX_TENTHS_C = 600
# Default out-of-band tolerance: one degree either side of setpoint.
COOLING_DEFAULT_TOLERANCE_TENTHS_C = 10
COOLING_MAX_TOLERANCE_TENTHS_C = 1000

NETWORK_MAX_BANDWIDTH_MBPS = 1_000_000
NETWORK_MAX_LATENCY_MILLI_MS = 60_000_000
# Default SLA target: 99.00% of checks ok over the reported range.
NETWORK_DEFAULT_SLA_TARGET_BPS = 9900
# Default transfer efficiency: protocol overhead eats a tenth.
NETWORK_DEFAULT_EFFICIENCY_BPS = 9000
