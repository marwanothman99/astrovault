"""Migration data, version 8: observing constraints on proposals.

A proposal carries one constraint profile: minimum altitude and minimum
Moon separation in exact tenths of a degree, maximum airmass in exact
tenths, maximum Moon illumination in whole percent, and the required
twilight level. Existing proposals take the network defaults (20
degrees, airmass 2.0, any illumination, no separation floor,
astronomical darkness) so upgrading changes no proposal's meaning
beyond making its implicit constraints explicit. Append-only: released
migrations are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

ASTRONOMY_MIGRATIONS: tuple[Migration, ...] = (
    (
        8,
        (
            "ALTER TABLE proposals ADD COLUMN min_altitude_tenths INTEGER NOT NULL "
            "DEFAULT 200 CHECK (min_altitude_tenths BETWEEN 0 AND 900)",
            "ALTER TABLE proposals ADD COLUMN max_airmass_tenths INTEGER NOT NULL "
            "DEFAULT 20 CHECK (max_airmass_tenths BETWEEN 10 AND 400)",
            "ALTER TABLE proposals ADD COLUMN max_moon_illumination_percent "
            "INTEGER NOT NULL DEFAULT 100 "
            "CHECK (max_moon_illumination_percent BETWEEN 0 AND 100)",
            "ALTER TABLE proposals ADD COLUMN min_moon_separation_tenths "
            "INTEGER NOT NULL DEFAULT 0 "
            "CHECK (min_moon_separation_tenths BETWEEN 0 AND 1800)",
            "ALTER TABLE proposals ADD COLUMN twilight_level TEXT NOT NULL "
            "DEFAULT 'astronomical' "
            "CHECK (twilight_level IN ('civil', 'nautical', 'astronomical'))",
        ),
    ),
)
