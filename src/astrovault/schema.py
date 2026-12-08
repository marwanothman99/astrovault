"""Append-only schema migrations, assembled from migration data modules.

Each migration is a version number and the statements that
move the schema from the previous version to this one, in a
per-era ``schema_migrations_*`` data module so no file grows
without bound. Migrations are never edited after release;
new structure arrives as a new entry (version 30 adds
multi-messenger gravitational-wave follow-up). The store checks contiguity and
applies all pending migrations in one transaction, so an
upgrade is all-or-nothing and a database upgraded from any
earlier version reaches the same shape as a fresh one.
Reference data is not seeded by migrations: seeding is an
audited operator act, not a silent schema side effect.
"""

from __future__ import annotations

from astrovault.schema_migrations_ao import AO_MIGRATIONS
from astrovault.schema_migrations_astrometry import ASTROMETRY_MIGRATIONS
from astrovault.schema_migrations_astronomy import ASTRONOMY_MIGRATIONS
from astrovault.schema_migrations_commerce import COMMERCE_MIGRATIONS
from astrovault.schema_migrations_data import REGISTRY_MIGRATIONS, Migration
from astrovault.schema_migrations_engineering import ENGINEERING_MIGRATIONS
from astrovault.schema_migrations_exoplanets import EXOPLANET_MIGRATIONS
from astrovault.schema_migrations_facilities import FACILITY_MIGRATIONS
from astrovault.schema_migrations_grants import GRANT_MIGRATIONS
from astrovault.schema_migrations_gw import GW_MIGRATIONS
from astrovault.schema_migrations_microlensing import MICROLENSING_MIGRATIONS
from astrovault.schema_migrations_minor_planets import MINOR_PLANET_MIGRATIONS
from astrovault.schema_migrations_observability import OBSERVABILITY_MIGRATIONS
from astrovault.schema_migrations_operations import OPERATIONS_MIGRATIONS
from astrovault.schema_migrations_optics import OPTICS_MIGRATIONS
from astrovault.schema_migrations_photometry import PHOTOMETRY_MIGRATIONS
from astrovault.schema_migrations_pipeline import PIPELINE_MIGRATIONS
from astrovault.schema_migrations_portability import PORTABILITY_MIGRATIONS
from astrovault.schema_migrations_preservation import PRESERVATION_MIGRATIONS
from astrovault.schema_migrations_publications import PUBLICATION_MIGRATIONS
from astrovault.schema_migrations_radio import RADIO_MIGRATIONS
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
    *MINOR_PLANET_MIGRATIONS,
    *MICROLENSING_MIGRATIONS,
    *RADIO_MIGRATIONS,
    *AO_MIGRATIONS,
    *GW_MIGRATIONS,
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
        "minor_planets",
        "occultation_events",
        "alert_streams",
        "microlensing_events",
        "antennas",
        "antenna_arrays",
        "radio_observations",
        "ao_systems",
        "guide_stars",
        "ao_sessions",
        "ao_error_budgets",
        "gw_events",
        "skymap_tiles",
        "counterpart_candidates",
        "gw_campaigns",
    }
)
