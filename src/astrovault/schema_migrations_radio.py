"""Migration data, version 28: radio interferometry.

``antennas`` is one dish: its site, diameter in milli-metres,
mount vocabulary, lifecycle status, and local east/north/up
position in milli-metres in the common frame its arrays survey
in (see ``vocab_radio`` for why the frame is the operator's
declaration, not derived from the site). ``antenna_arrays`` is
one named array; ``array_antennas`` is its membership, one row
per member dish, unique per array-and-antenna pair so a dish
cannot be counted twice in one array's baselines. Baseline
counts and lengths are derived from membership and positions,
never stored, so they cannot disagree with the dishes.

``radio_observations`` is one declared radio observing block:
array, catalogue target, centre frequency and bandwidth in
milli-megahertz, integration minutes inside a stated
minute-aligned UTC window, an optional observing-run link, an
optional stated SEFD in milli-janskys with its polarisation
count for sensitivity reporting, and a
scheduled/observing/completed/failed/cancelled lifecycle.
``rfi_events`` is one radio-frequency-interference report
against a site, an array, or both, with its own UTC window,
frequency range in milli-megahertz, strength in tenths of a
decibel, source vocabulary, and open/mitigated status.
Vocabulary columns carry CHECK constraints mirroring
``vocab_radio``. Append-only: released migrations are never
edited. See ``schema.py``.

Upgrade behaviour: no backfill. No antenna, array, observation,
or interference event can be inferred from existing telescopes
or runs -- an optical telescope is not a dish with a surveyed
ENU position -- so an empty radio section on an upgraded
database is the truthful state, and operators declare hardware
explicitly, each act audited.
Why the checks live in the schema too
------------------------------------
Domain validation refuses bad statements with typed errors, but
the CHECK constraints repeat the vocabularies and bounds in the
database itself, so a hand-edited row or a future import path
cannot store a bandwidth wider than twice its centre frequency
or an RFI event attached to neither a site nor an array. The
bandwidth check is the load-bearing one: band edges are doubled
integers in the overlap arithmetic, and a lower edge at or
below zero frequency would make that arithmetic lie quietly.
The membership uniqueness constraint is the other guard: a
duplicated member would inflate the derived baseline count
``n(n-1)/2`` without any dish existing twice.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

RADIO_MIGRATIONS: tuple[Migration, ...] = (
    (
        28,
        (
            """
            CREATE TABLE antennas (
                code TEXT PRIMARY KEY,
                site_code TEXT NOT NULL REFERENCES sites(code),
                name TEXT NOT NULL,
                diameter_milli_m INTEGER NOT NULL,
                mount TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'operational',
                east_milli_m INTEGER NOT NULL DEFAULT 0,
                north_milli_m INTEGER NOT NULL DEFAULT 0,
                up_milli_m INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (mount IN ('alt-az', 'equatorial', 'transit', 'fixed')),
                CHECK (status IN ('operational', 'maintenance', 'offline')),
                CHECK (diameter_milli_m >= 100 AND diameter_milli_m <= 600000),
                CHECK (east_milli_m >= -20000000000
                       AND east_milli_m <= 20000000000),
                CHECK (north_milli_m >= -20000000000
                       AND north_milli_m <= 20000000000),
                CHECK (up_milli_m >= -20000000000
                       AND up_milli_m <= 20000000000)
            )
            """,
            "CREATE INDEX antennas_site_idx ON antennas(site_code, code)",
            "CREATE INDEX antennas_status_idx ON antennas(status, code)",
            """
            CREATE TABLE antenna_arrays (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'operational',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('operational', 'maintenance', 'offline'))
            )
            """,
            "CREATE INDEX antenna_arrays_status_idx ON antenna_arrays(status, code)",
            """
            CREATE TABLE array_antennas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                array_code TEXT NOT NULL REFERENCES antenna_arrays(code),
                antenna_code TEXT NOT NULL REFERENCES antennas(code),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (array_code, antenna_code)
            )
            """,
            "CREATE INDEX array_antennas_array_idx ON array_antennas(array_code, id)",
            "CREATE INDEX array_antennas_antenna_idx ON array_antennas(antenna_code, id)",
            """
            CREATE TABLE radio_observations (
                code TEXT PRIMARY KEY,
                array_code TEXT NOT NULL REFERENCES antenna_arrays(code),
                target_code TEXT NOT NULL REFERENCES targets(code),
                run_code TEXT REFERENCES observing_runs(code),
                frequency_milli_mhz INTEGER NOT NULL,
                bandwidth_milli_mhz INTEGER NOT NULL,
                integration_minutes INTEGER NOT NULL,
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                sefd_milli_jy INTEGER,
                polarisations INTEGER NOT NULL DEFAULT 2,
                status TEXT NOT NULL DEFAULT 'scheduled',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('scheduled', 'observing', 'completed',
                                  'failed', 'cancelled')),
                CHECK (frequency_milli_mhz >= 1000
                       AND frequency_milli_mhz <= 1000000000),
                CHECK (bandwidth_milli_mhz >= 1
                       AND bandwidth_milli_mhz <= 1000000000),
                CHECK (bandwidth_milli_mhz < 2 * frequency_milli_mhz),
                CHECK (integration_minutes >= 1 AND integration_minutes <= 10080),
                CHECK (ends_at > starts_at),
                CHECK (sefd_milli_jy IS NULL
                       OR (sefd_milli_jy >= 1 AND sefd_milli_jy <= 1000000000)),
                CHECK (polarisations IN (1, 2))
            )
            """,
            "CREATE INDEX radio_observations_array_idx "
            "ON radio_observations(array_code, starts_at, code)",
            "CREATE INDEX radio_observations_target_idx "
            "ON radio_observations(target_code, starts_at, code)",
            "CREATE INDEX radio_observations_status_idx "
            "ON radio_observations(status, starts_at, code)",
            "CREATE INDEX radio_observations_run_idx ON radio_observations(run_code, code)",
            """
            CREATE TABLE rfi_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                site_code TEXT REFERENCES sites(code),
                array_code TEXT REFERENCES antenna_arrays(code),
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                frequency_min_milli_mhz INTEGER NOT NULL,
                frequency_max_milli_mhz INTEGER NOT NULL,
                strength_db_tenths INTEGER NOT NULL,
                source TEXT NOT NULL DEFAULT 'unknown',
                status TEXT NOT NULL DEFAULT 'open',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (site_code IS NOT NULL OR array_code IS NOT NULL),
                CHECK (source IN ('satellite', 'radar', 'mobile', 'power-line',
                                  'vehicle', 'local-equipment', 'unknown')),
                CHECK (status IN ('open', 'mitigated')),
                CHECK (ends_at > starts_at),
                CHECK (frequency_min_milli_mhz >= 1000
                       AND frequency_min_milli_mhz <= 1000000000),
                CHECK (frequency_max_milli_mhz >= 1000
                       AND frequency_max_milli_mhz <= 1000000000),
                CHECK (frequency_min_milli_mhz <= frequency_max_milli_mhz),
                CHECK (strength_db_tenths >= -1000 AND strength_db_tenths <= 2000)
            )
            """,
            "CREATE INDEX rfi_events_site_idx ON rfi_events(site_code, starts_at, id)",
            "CREATE INDEX rfi_events_array_idx ON rfi_events(array_code, starts_at, id)",
            "CREATE INDEX rfi_events_status_idx ON rfi_events(status, starts_at, id)",
        ),
    ),
)
