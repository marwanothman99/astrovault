"""Headline science-programme counts: funding, releases, optics,
publications, VO, exoplanets, and spectroscopy.

Split from ``metrics`` at the section seam, under the same rule as
``metrics_counts_ops``: one grouped query per section, shared by
metrics and health. Spectroscopy counts follow it too -- lamps
near lifetime use the identical ninety-percent rule the lamp
payload uses, computed in SQL from the same stored minutes, so
the metrics page and the lamp listing cannot disagree.

Science counts describe the archive's shape
-------------------------------------------
Where operations counts describe backlog, science counts
describe what the observatory has accumulated: targets by type,
exposures by instrument, spectra reduced, velocities measured.
They answer "how much science is in here and where" for
planning and reporting, and they change slowly. Keeping them in
their own sections, split from operations at the seam where
the readers differ, means a change to a backlog definition
cannot accidentally move a science total that a report quoted.

Status breakdowns
-----------------
Entities with lifecycles are counted by status through the
shared status-count statements, so a new status word appears in
metrics the moment the vocabulary declares it, with a count of
zero until rows use it. A status that exists in data but not in
the vocabulary would be a schema bug, and the hygiene tests
compare the two so it cannot arise quietly.

Slow numbers, stable definitions
--------------------------------
Science totals are quoted in reports and proposals, so their
definitions change rarely and only with changelog entries. A
total that silently changed meaning between two annual reports
would manufacture a trend; stability of definition is worth
more than elegance of definition, and the section docstrings
record what each total has always meant.

Archive shape guides planning
-----------------------------
Knowing how many targets, exposures, and spectra the archive
holds, by kind and status, is how programme planning starts:
what follow-up is possible, what calibration is missing, what
a proposal can honestly promise. These counts are that
starting point, kept stable so plans compare across seasons.
"""




from __future__ import annotations

from astrovault.iq_reports import latest_night_seeing
from astrovault.metrics_counts_ops import counts_row
from astrovault.mirror_reports import recoat_due_count
from astrovault.store import Store
from astrovault.transit_observability import upcoming_observable_transits


def funding_counts(store: Store) -> dict[str, int]:
    """Headline grant/agreement figures, one set-based query.

    Shared by metrics and health: active grants, budget remaining
    cents across active grants (award totals minus approved and
    reimbursed spending; pending recorded spending does not count),
    milestones overdue today (derived, pending/submitted past due),
    expenditures awaiting a segregated decision, agreements in force
    today (stored active and not past their end date), and in-kind
    value pledged but not yet verified.
    """
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM grants WHERE status = 'active') AS active_grants, "
        "(SELECT COALESCE(SUM(g.total_amount_cents), 0) FROM grants g "
        "WHERE g.status = 'active') - "
        "(SELECT COALESCE(SUM(e.amount_cents), 0) FROM expenditures e "
        "JOIN grants g ON g.code = e.grant_code WHERE g.status = 'active' "
        "AND e.status IN ('approved', 'reimbursed')) "
        "AS budget_remaining_cents, "
        "(SELECT COUNT(*) FROM grant_milestones "
        "WHERE status IN ('pending', 'submitted') AND due_on < date('now')) "
        "AS overdue_milestones, "
        "(SELECT COUNT(*) FROM expenditures WHERE status = 'recorded') "
        "AS pending_expenditures, "
        "(SELECT COUNT(*) FROM partner_agreements WHERE status = 'active' "
        "AND ends_on >= date('now')) AS active_agreements, "
        "(SELECT COALESCE(SUM(valued_cents), 0) FROM inkind_contributions "
        "WHERE status != 'verified') AS unverified_inkind_cents",
    )


def release_counts(store: Store) -> dict[str, int]:
    """Headline release/citizen-science figures, one set-based query.

        Shared by metrics and health: published and frozen releases,
        release items, active classification projects, subjects by
        outcome (consensus, retired without consensus awaiting experts,
        expert-resolved), gold-standard subjects, total classifications,
        and pending classifications — votes still needed to retire every
        open subject, summed exactly per project retirement count.

        Pending classifications is a workload figure, not a subject
        count: a project retiring subjects at five votes with ten open
        subjects holding two votes each reports thirty pending
        classifications. Terminal subjects contribute nothing even when
        they retired below the count through an expert verdict, and
        gold-standard subjects count like any other open subject because
        they still need volunteer votes to retire. Published releases are
    counted by stored status, so a withdrawn release that was once
    published no longer counts as published in either summary.
    Frozen releases are reported separately because they are the
    publication pipeline: each one is either waiting for an embargo
    to pass or ready to publish immediately. Draft releases are not
    headlined; they are still being assembled by their curators.
    """
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM data_releases WHERE status = 'published') "
        "AS published_releases, "
        "(SELECT COUNT(*) FROM data_releases WHERE status = 'frozen') AS frozen_releases, "
        "(SELECT COUNT(*) FROM release_items) AS release_items, "
        "(SELECT COUNT(*) FROM classification_projects WHERE status = 'active') "
        "AS active_classification_projects, "
        "(SELECT COUNT(*) FROM classification_subjects WHERE status = 'consensus') "
        "AS consensus_subjects, "
        "(SELECT COUNT(*) FROM classification_subjects "
        "WHERE status = 'retired-no-consensus') AS retired_no_consensus_subjects, "
        "(SELECT COUNT(*) FROM classification_subjects "
        "WHERE status = 'expert-resolved') AS expert_resolved_subjects, "
        "(SELECT COUNT(*) FROM classification_subjects WHERE is_gold = 1) "
        "AS gold_subjects, "
        "(SELECT COUNT(*) FROM classifications) AS classifications, "
        "(SELECT COALESCE(SUM(MAX(p.retirement_count - s.classification_count, 0)), 0) "
        "FROM classification_subjects s "
        "JOIN classification_projects p ON p.code = s.project_code "
        "WHERE s.status IN ('unclassified', 'in-progress')) AS pending_classifications",
    )


def optics_counts(store: Store) -> dict[str, object]:
    """Headline optics figures, shared by metrics and health.

    Mirrors by lifecycle status, mirrors due for recoating today
    (predicted reflectivity below the default threshold, the same
    arithmetic as the recoat-due report), cleaning/IQ/throughput
    record counts, and the median seeing of the most recent night
    with image-quality readings.

    The recoat-due count judges installed and stored mirrors only:
    a mirror already in coating is being fixed, and a retired one
    is done, so neither should keep a health summary amber. The
    last-night seeing figures are null until the first
    image-quality reading exists, rather than reporting a median
    of nothing as zero arcseconds. Counts are set-based subqueries
    in one statement, like every other summary here, so metrics
    stays a handful of queries however large the fleet grows. The
    optics block is deliberately headline-only: the recoat-due and
    optic-train reports carry the per-mirror detail an operator
    acts on, while metrics answers whether anything needs looking
    at today and how good last night was.
    """
    counts = counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM mirrors WHERE status = 'installed') "
        "AS installed_mirrors, "
        "(SELECT COUNT(*) FROM mirrors WHERE status = 'stored') AS stored_mirrors, "
        "(SELECT COUNT(*) FROM mirrors WHERE status = 'in-coating') "
        "AS in_coating_mirrors, "
        "(SELECT COUNT(*) FROM mirrors WHERE status = 'retired') AS retired_mirrors, "
        "(SELECT COUNT(*) FROM mirror_cleanings) AS mirror_cleanings, "
        "(SELECT COUNT(*) FROM image_quality_readings) AS image_quality_readings, "
        "(SELECT COUNT(*) FROM throughput_measurements) AS throughput_measurements",
    )
    latest = latest_night_seeing(store)
    return {
        **counts,
        "recoat_due_mirrors": recoat_due_count(store),
        "last_night": latest["last_night"],
        "median_seeing_last_night_milli_arcsec": latest["median_seeing_milli_arcsec"],
        "last_night_iq_readings": latest["readings"],
    }


def publication_counts(store: Store) -> dict[str, int]:
    """Headline publication figures, one set-based query.

    Shared by metrics and health: publications by editorial stage
    that matters for reporting (draft pipeline, accepted, published),
    total citations across every record and across impact-bearing
    ones, and the authorship/link/snapshot child counts. Published
    count and citations total are the headline pair facility
    reporting quotes; the rest keeps the pipeline visible beside it.
    """
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM publications) AS publications, "
        "(SELECT COUNT(*) FROM publications WHERE status = 'draft') "
        "AS draft_publications, "
        "(SELECT COUNT(*) FROM publications WHERE status = 'accepted') "
        "AS accepted_publications, "
        "(SELECT COUNT(*) FROM publications WHERE status = 'published') "
        "AS published_publications, "
        "(SELECT COALESCE(SUM(citation_count), 0) FROM publications) "
        "AS citations_total, "
        "(SELECT COALESCE(SUM(citation_count), 0) FROM publications "
        "WHERE status IN ('accepted', 'published')) AS impact_citations_total, "
        "(SELECT COUNT(*) FROM publication_authors) AS publication_authors, "
        "(SELECT COUNT(*) FROM citation_snapshots) AS citation_snapshots, "
        "(SELECT COUNT(*) FROM publication_proposals) AS publication_proposal_links, "
        "(SELECT COUNT(*) FROM publication_grants) AS publication_grant_links",
    )


def vo_counts(store: Store) -> dict[str, int]:
    """Headline VO figures, one set-based query.

    Shared by metrics and health: saved ADQL queries total and
    public, and how many saved-query runs have been recorded.
    """
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM saved_queries) AS saved_queries, "
        "(SELECT COUNT(*) FROM saved_queries WHERE visibility = 'public') "
        "AS public_saved_queries, "
        "(SELECT COALESCE(SUM(run_count), 0) FROM saved_queries) "
        "AS saved_query_runs",
    )


def exoplanet_counts(store: Store) -> dict[str, int]:
    """Headline exoplanet figures, shared by metrics and health.

    Candidates by follow-up status, transit/RV observation totals,
    ephemeris versions applied, and transit centres in the next
    week observable from at least one non-decommissioned site
    (``transit_observability.upcoming_observable_transits``).
    """
    counts = counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM planet_candidates) AS planet_candidates, "
        "(SELECT COUNT(*) FROM planet_candidates WHERE status = 'candidate') "
        "AS candidate_planets, "
        "(SELECT COUNT(*) FROM planet_candidates WHERE status = 'confirmed') "
        "AS confirmed_planets, "
        "(SELECT COUNT(*) FROM planet_candidates "
        "WHERE status = 'false-positive') AS false_positive_planets, "
        "(SELECT COUNT(*) FROM transit_observations) AS transit_observations, "
        "(SELECT COUNT(*) FROM transit_observations WHERE status = 'detected') "
        "AS detected_transits, "
        "(SELECT COUNT(*) FROM rv_observations) AS rv_observations, "
        "(SELECT COUNT(*) FROM ephemeris_versions) AS ephemeris_versions",
    )
    counts["upcoming_observable_transits_7d"] = upcoming_observable_transits(store)
    return counts


def spectroscopy_counts(store: Store) -> dict[str, int]:
    """Headline spectroscopy figures, shared by metrics and health.

    Lamps by service state with near/over-lifetime counts judged
    by the same ninety-percent rule lamp payloads use, wavelength
    solutions by status (active is the calibration in force),
    catalogue lines by source, and features by kind with how many
    carry a derived redshift.
    """
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM arc_lamps) AS arc_lamps, "
        "(SELECT COUNT(*) FROM arc_lamps WHERE status = 'installed') "
        "AS installed_lamps, "
        "(SELECT COUNT(*) FROM arc_lamps WHERE status = 'spare') AS spare_lamps, "
        "(SELECT COUNT(*) FROM arc_lamps WHERE status = 'failed') AS failed_lamps, "
        "(SELECT COUNT(*) FROM arc_lamps WHERE status != 'retired' "
        "AND used_minutes * 10000 >= 9000 * lifetime_hours * 60) "
        "AS lamps_near_lifetime, "
        "(SELECT COUNT(*) FROM arc_lamps "
        "WHERE used_minutes > lifetime_hours * 60) AS lamps_over_lifetime, "
        "(SELECT COUNT(*) FROM lamp_usage_log) AS lamp_usage_entries, "
        "(SELECT COUNT(*) FROM lamp_lines WHERE source = 'reference') "
        "AS reference_lamp_lines, "
        "(SELECT COUNT(*) FROM lamp_lines WHERE source = 'custom') "
        "AS custom_lamp_lines, "
        "(SELECT COUNT(*) FROM wavelength_solutions WHERE status = 'active') "
        "AS active_wavelength_solutions, "
        "(SELECT COUNT(*) FROM wavelength_solutions WHERE status = 'draft') "
        "AS draft_wavelength_solutions, "
        "(SELECT COUNT(*) FROM wavelength_solutions WHERE status = 'superseded') "
        "AS superseded_wavelength_solutions, "
        "(SELECT COUNT(*) FROM wave_solution_matches) AS wave_solution_matches, "
        "(SELECT COUNT(*) FROM spectral_features) AS spectral_features, "
        "(SELECT COUNT(*) FROM spectral_features WHERE kind = 'emission') "
        "AS emission_features, "
        "(SELECT COUNT(*) FROM spectral_features WHERE kind = 'absorption') "
        "AS absorption_features, "
        "(SELECT COUNT(*) FROM spectral_features WHERE redshift_micro IS NOT NULL) "
        "AS features_with_redshift",
    )
