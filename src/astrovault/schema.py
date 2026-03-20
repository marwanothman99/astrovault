"""Append-only schema migrations, assembled from migration data modules.

Each migration is a version number and the statements that move the schema
from the previous version to this one. Migrations are never edited after
release; new structure arrives as a new entry in the newest data module
(``schema_migrations_data`` for versions 1-2,
``schema_migrations_operations`` for versions 3-4,
``schema_migrations_safety`` for version 5,
``schema_migrations_commerce`` for version 6,
``schema_migrations_portability`` for version 7, and
``schema_migrations_astronomy`` for version 8 and
``schema_migrations_staff`` for version 9, and
``schema_migrations_pipeline`` for version 10, and
``schema_migrations_tac`` for version 11, and
``schema_migrations_engineering`` for version 12, and
``schema_migrations_surveys`` for version 13, and
``schema_migrations_grants`` for version 14, and
``schema_migrations_releases`` for version 15, and
``schema_migrations_preservation`` for version 16, and
``schema_migrations_facilities`` for version 17, and
``schema_migrations_optics`` for version 18, and
``schema_migrations_publications`` for version 19, and
``schema_migrations_observability`` for version 20, and
``schema_migrations_vo`` for version 21, and
``schema_migrations_exoplanets`` for version 22, and
``schema_migrations_spectroscopy`` for version 23, and
``schema_migrations_photometry`` for version 24, and
``schema_migrations_astrometry`` for version 25, a new module per era so
no file grows without bound). The store checks contiguity and applies
all pending migrations in one transaction (all-or-nothing upgrade).

Migration twenty-three adds the spectroscopy tables as an
append-only step like its predecessors: no existing table
is altered, no row is rewritten, and a database upgraded
from any earlier version reaches the same shape as a fresh
one.  Reference lamp lines are deliberately not seeded by
the migration.  Seeding is an audited operator act with a
lamp-type choice attached; a migration that populated the
catalogue would make that choice silently, for every site,
including the ones whose lamps the catalogue does not match.
"""

from __future__ import annotations

from astrovault.schema_migrations_astrometry import ASTROMETRY_MIGRATIONS
from astrovault.schema_migrations_astronomy import ASTRONOMY_MIGRATIONS
from astrovault.schema_migrations_commerce import COMMERCE_MIGRATIONS
from astrovault.schema_migrations_data import REGISTRY_MIGRATIONS, Migration
from astrovault.schema_migrations_engineering import ENGINEERING_MIGRATIONS
from astrovault.schema_migrations_exoplanets import EXOPLANET_MIGRATIONS
from astrovault.schema_migrations_facilities import FACILITY_MIGRATIONS
from astrovault.schema_migrations_grants import GRANT_MIGRATIONS
from astrovault.schema_migrations_observability import OBSERVABILITY_MIGRATIONS
from astrovault.schema_migrations_operations import OPERATIONS_MIGRATIONS
from astrovault.schema_migrations_optics import OPTICS_MIGRATIONS
from astrovault.schema_migrations_photometry import PHOTOMETRY_MIGRATIONS
from astrovault.schema_migrations_pipeline import PIPELINE_MIGRATIONS
from astrovault.schema_migrations_portability import PORTABILITY_MIGRATIONS
from astrovault.schema_migrations_preservation import PRESERVATION_MIGRATIONS
from astrovault.schema_migrations_publications import PUBLICATION_MIGRATIONS
from astrovault.schema_migrations_releases import RELEASE_MIGRATIONS
from astrovault.schema_migrations_safety import SAFETY_MIGRATIONS
from astrovault.schema_migrations_spectroscopy import SPECTROSCOPY_MIGRATIONS
from astrovault.schema_migrations_staff import STAFF_MIGRATIONS
from astrovault.schema_migrations_surveys import SURVEY_MIGRATIONS
from astrovault.schema_migrations_tac import TAC_MIGRATIONS
from astrovault.schema_migrations_vo import VO_MIGRATIONS

__all__ = ["CODE_TABLES", "LATEST_VERSION", "MIGRATIONS", "Migration"]

MIGRATIONS: tuple[Migration, ...] = (
    *REGISTRY_MIGRATIONS,
    *OPERATIONS_MIGRATIONS,
    *SAFETY_MIGRATIONS,
    *COMMERCE_MIGRATIONS,
    *PORTABILITY_MIGRATIONS,
    *ASTRONOMY_MIGRATIONS,
    *STAFF_MIGRATIONS,
    *PIPELINE_MIGRATIONS,
    *TAC_MIGRATIONS,
    *ENGINEERING_MIGRATIONS,
    *SURVEY_MIGRATIONS,
    *GRANT_MIGRATIONS,
    *RELEASE_MIGRATIONS,
    *PRESERVATION_MIGRATIONS,
    *FACILITY_MIGRATIONS,
    *OPTICS_MIGRATIONS,
    *PUBLICATION_MIGRATIONS,
    *OBSERVABILITY_MIGRATIONS,
    *VO_MIGRATIONS,
    *EXOPLANET_MIGRATIONS,
    *SPECTROSCOPY_MIGRATIONS,
    *PHOTOMETRY_MIGRATIONS,
    *ASTROMETRY_MIGRATIONS,
)

LATEST_VERSION = MIGRATIONS[-1][0]

# Tables keyed by a stable ``code`` primary key. This is the one allowlist
# the store and list queries consult before interpolating a table name.
CODE_TABLES = frozenset(
    {
        "sites",
        "telescopes",
        "instruments",
        "institutions",
        "investigators",
        "observing_cycles",
        "proposals",
        "targets",
        "observing_runs",
        "calibration_plans",
        "data_products",
        "archive_locations",
        "maintenance_windows",
        "safety_interlocks",
        "incidents",
        "visitor_programs",
        "bookings",
        "invoices",
        "actors",
        "staff_members",
        "shifts",
        "swap_requests",
        "handovers",
        "instrument_configs",
        "pipeline_jobs",
        "tac_panels",
        "research_programs",
        "telemetry_channels",
        "alerts",
        "pointing_models",
        "detector_characterisations",
        "survey_fields",
        "survey_programs",
        "transient_events",
        "followup_requests",
        "funding_sources",
        "grants",
        "expenditures",
        "partner_agreements",
        "inkind_contributions",
        "grant_milestones",
        "data_releases",
        "classification_projects",
        "classification_subjects",
        "preservation_policies",
        "fixity_audits",
        "media_migrations",
        "enclosures",
        "power_systems",
        "outage_events",
        "cooling_systems",
        "network_links",
        "mirrors",
        "publications",
        "saved_queries",
        "planet_candidates",
        "arc_lamps",
        "wavelength_solutions",
        "standard_stars",
        "astrometric_solutions",
    }
)
