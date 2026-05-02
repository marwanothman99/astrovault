"""Entity-count registry data, science segment.

The final segment of the single declared registry assembled
in ``entity_registry``; new science tables append here.
"""

from __future__ import annotations

from astrovault.entity_counts_core import EntityCount

SCIENCE_ENTITY_COUNTS: tuple[EntityCount, ...] = (
    EntityCount(
        "grant_budget_lines", "grant_budget_lines", "SELECT COUNT(*) AS n FROM grant_budget_lines"
    ),
    EntityCount("release_items", "release_items", "SELECT COUNT(*) AS n FROM release_items"),
    EntityCount(
        "classification_options",
        "classification_options",
        "SELECT COUNT(*) AS n FROM classification_options",
    ),
    EntityCount("classifications", "classifications", "SELECT COUNT(*) AS n FROM classifications"),
    EntityCount("product_copies", "product_copies", "SELECT COUNT(*) AS n FROM product_copies"),
    EntityCount(
        "enclosure_events", "enclosure_events", "SELECT COUNT(*) AS n FROM enclosure_events"
    ),
    EntityCount("power_readings", "power_readings", "SELECT COUNT(*) AS n FROM power_readings"),
    EntityCount(
        "outage_affected_systems",
        "outage_affected_systems",
        "SELECT COUNT(*) AS n FROM outage_affected_systems",
    ),
    EntityCount(
        "cooling_readings", "cooling_readings", "SELECT COUNT(*) AS n FROM cooling_readings"
    ),
    EntityCount("link_checks", "link_checks", "SELECT COUNT(*) AS n FROM link_checks"),
    EntityCount("mirror_events", "mirror_events", "SELECT COUNT(*) AS n FROM mirror_events"),
    EntityCount(
        "mirror_cleanings", "mirror_cleanings", "SELECT COUNT(*) AS n FROM mirror_cleanings"
    ),
    EntityCount(
        "image_quality_readings",
        "image_quality_readings",
        "SELECT COUNT(*) AS n FROM image_quality_readings",
    ),
    EntityCount(
        "throughput_measurements",
        "throughput_measurements",
        "SELECT COUNT(*) AS n FROM throughput_measurements",
    ),
    EntityCount(
        "citation_snapshots", "citation_snapshots", "SELECT COUNT(*) AS n FROM citation_snapshots"
    ),
    EntityCount(
        "publication_authors",
        "publication_authors",
        "SELECT COUNT(*) AS n FROM publication_authors",
    ),
    EntityCount(
        "publication_proposals",
        "publication_proposals",
        "SELECT COUNT(*) AS n FROM publication_proposals",
    ),
    EntityCount(
        "publication_products",
        "publication_products",
        "SELECT COUNT(*) AS n FROM publication_products",
    ),
    EntityCount(
        "publication_releases",
        "publication_releases",
        "SELECT COUNT(*) AS n FROM publication_releases",
    ),
    EntityCount(
        "publication_grants", "publication_grants", "SELECT COUNT(*) AS n FROM publication_grants"
    ),
    EntityCount("error_events", "error_events", "SELECT COUNT(*) AS n FROM error_events"),
    EntityCount("saved_queries", "saved_queries", "SELECT COUNT(*) AS n FROM saved_queries"),
    EntityCount(
        "planet_candidates",
        "planet_candidates",
        "SELECT COUNT(*) AS n FROM planet_candidates",
        "planet_candidate",
        "SELECT status, COUNT(*) AS n FROM planet_candidates GROUP BY status",
    ),
    EntityCount(
        "ephemeris_versions", "ephemeris_versions", "SELECT COUNT(*) AS n FROM ephemeris_versions"
    ),
    EntityCount(
        "transit_observations",
        "transit_observations",
        "SELECT COUNT(*) AS n FROM transit_observations",
    ),
    EntityCount("rv_observations", "rv_observations", "SELECT COUNT(*) AS n FROM rv_observations"),
    EntityCount(
        "arc_lamps",
        "arc_lamps",
        "SELECT COUNT(*) AS n FROM arc_lamps",
        "arc_lamp",
        "SELECT status, COUNT(*) AS n FROM arc_lamps GROUP BY status",
    ),
    EntityCount("lamp_usage_log", "lamp_usage_log", "SELECT COUNT(*) AS n FROM lamp_usage_log"),
    EntityCount("lamp_lines", "lamp_lines", "SELECT COUNT(*) AS n FROM lamp_lines"),
    EntityCount(
        "wavelength_solutions",
        "wavelength_solutions",
        "SELECT COUNT(*) AS n FROM wavelength_solutions",
        "wavelength_solution",
        "SELECT status, COUNT(*) AS n FROM wavelength_solutions GROUP BY status",
    ),
    EntityCount(
        "wave_solution_matches",
        "wave_solution_matches",
        "SELECT COUNT(*) AS n FROM wave_solution_matches",
    ),
    EntityCount(
        "spectral_features", "spectral_features", "SELECT COUNT(*) AS n FROM spectral_features"
    ),
    EntityCount(
        "photometry_points", "photometry_points", "SELECT COUNT(*) AS n FROM photometry_points"
    ),
    EntityCount("comp_stars", "comp_stars", "SELECT COUNT(*) AS n FROM comp_stars"),
    EntityCount(
        "standard_stars",
        "standard_stars",
        "SELECT COUNT(*) AS n FROM standard_stars",
        "standard_star",
        "SELECT status, COUNT(*) AS n FROM standard_stars GROUP BY status",
    ),
    EntityCount(
        "standard_star_magnitudes",
        "standard_star_magnitudes",
        "SELECT COUNT(*) AS n FROM standard_star_magnitudes",
    ),
    EntityCount("eclipse_events", "eclipse_events", "SELECT COUNT(*) AS n FROM eclipse_events"),
    EntityCount(
        "astrometric_solutions",
        "astrometric_solutions",
        "SELECT COUNT(*) AS n FROM astrometric_solutions",
        "astrometric_solution",
        "SELECT status, COUNT(*) AS n FROM astrometric_solutions GROUP BY status",
    ),
    EntityCount(
        "position_measurements",
        "position_measurements",
        "SELECT COUNT(*) AS n FROM position_measurements",
    ),
)
