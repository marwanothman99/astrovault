"""Operational metrics: record counts by status for the main entities.

One set-based ``UNION ALL`` query with ``GROUP BY status`` per entity; no
table is loaded into Python and no query runs per row. Entity names in the
result are the operator-facing singular nouns used by the audit trail.

Spectroscopy counts follow the same rule as every other
section: one grouped query per entity, no table loaded into
Python.  Lamps near lifetime are counted with the identical
ninety-percent rule the lamp payload uses, computed in SQL
from the same stored minutes and rated hours, so the metrics
page and the lamp listing cannot disagree about which lamps
need ordering.  Active solutions are counted rather than
listed here; the wavesol surface owns the per-setup answer,
and metrics only needs to know whether calibration coverage
exists at all.  Features with a redshift are counted beside
the total because that ratio is the identification backlog:
a growing gap between measured features and identified ones
is work waiting for a spectroscopist, visible at a glance.
"""

from __future__ import annotations

from astrovault.facility import facility_counts
from astrovault.iq_reports import latest_night_seeing
from astrovault.mirror_reports import recoat_due_count
from astrovault.preservation import preservation_counts
from astrovault.safety_common import safety_counts
from astrovault.sql_literals import STATUS_COUNTS_SQL
from astrovault.store import Store
from astrovault.telemetry_reports import stale_channels
from astrovault.transit_observability import upcoming_observable_transits

# (entity label, table, health count label) — static identifiers only,
# never user input. Health imports this registry instead of restating it.
ENTITIES = (
    ("site", "sites", "sites"),
    ("telescope", "telescopes", "telescopes"),
    ("instrument", "instruments", "instruments"),
    ("institution", "institutions", "institutions"),
    ("investigator", "investigators", "investigators"),
    ("cycle", "observing_cycles", "cycles"),
    ("proposal", "proposals", "proposals"),
    ("allocation", "allocations", "allocations"),
    ("target", "targets", "targets"),
    ("run", "observing_runs", "runs"),
    ("calibration_plan", "calibration_plans", "calibration_plans"),
    ("calibration_frame", "calibration_frames", "calibration_frames"),
    ("exposure", "exposures", "exposures"),
    ("product", "data_products", "products"),
    ("archive_location", "archive_locations", "archive_locations"),
    ("maintenance_window", "maintenance_windows", "maintenance_windows"),
    ("safety_interlock", "safety_interlocks", "safety_interlocks"),
    ("incident", "incidents", "incidents"),
    ("visitor_program", "visitor_programs", "visitor_programs"),
    ("booking", "bookings", "bookings"),
    ("invoice", "invoices", "invoices"),
    ("actor", "actors", "actors"),
    ("staff_member", "staff_members", "staff_members"),
    ("shift", "shifts", "shifts"),
    ("swap_request", "swap_requests", "swap_requests"),
    ("handover", "handovers", "handovers"),
    ("instrument_config", "instrument_configs", "instrument_configs"),
    ("pipeline_job", "pipeline_jobs", "pipeline_jobs"),
    ("notification", "notifications", "notifications"),
    ("panel", "tac_panels", "panels"),
    ("research_program", "research_programs", "research_programs"),
    ("review_assignment", "review_assignments", "review_assignments"),
    ("panel_recommendation", "panel_recommendations", "panel_recommendations"),
    ("data_rights_extension", "data_rights_extensions", "data_rights_extensions"),
    ("telemetry_channel", "telemetry_channels", "telemetry_channels"),
    ("alert", "alerts", "alerts"),
    ("pointing_model", "pointing_models", "pointing_models"),
    ("detector_characterisation", "detector_characterisations", "detector_characterisations"),
    ("survey_field", "survey_fields", "survey_fields"),
    ("survey_program", "survey_programs", "survey_programs"),
    ("transient_event", "transient_events", "transient_events"),
    ("followup_request", "followup_requests", "followup_requests"),
    ("funding_source", "funding_sources", "funding_sources"),
    ("grant", "grants", "grants"),
    ("expenditure", "expenditures", "expenditures"),
    ("partner_agreement", "partner_agreements", "partner_agreements"),
    ("inkind_contribution", "inkind_contributions", "inkind_contributions"),
    ("grant_milestone", "grant_milestones", "grant_milestones"),
    ("data_release", "data_releases", "data_releases"),
    ("classification_project", "classification_projects", "classification_projects"),
    ("classification_subject", "classification_subjects", "classification_subjects"),
    ("preservation_policy", "preservation_policies", "preservation_policies"),
    ("fixity_audit", "fixity_audits", "fixity_audits"),
    ("media_migration", "media_migrations", "media_migrations"),
    ("enclosure", "enclosures", "enclosures"),
    ("power_system", "power_systems", "power_systems"),
    ("outage", "outage_events", "outages"),
    ("cooling_system", "cooling_systems", "cooling_systems"),
    ("network_link", "network_links", "network_links"),
    ("mirror", "mirrors", "mirrors"),
    ("publication", "publications", "publications"),
    ("planet_candidate", "planet_candidates", "planet_candidates"),
    ("arc_lamp", "arc_lamps", "arc_lamps"),
    ("wavelength_solution", "wavelength_solutions", "wavelength_solutions"),
)


def _counts(store: Store, sql: str) -> dict[str, int]:
    """Run one single-row count query and return it as plain ints."""
    row = store.query_one(sql)
    return {key: int(value) for key, value in row.items()} if row else {}


def billing_counts(store: Store) -> dict[str, int]:
    """Headline visitor/billing figures, one set-based query.

    Shared by metrics and health, like ``safety_counts``: open programs
    (open or full), cents still outstanding on issued invoices, invoices
    overdue as of today (derived, never stored), and total credit minutes
    held across institution accounts.
    """
    return _counts(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM visitor_programs WHERE status IN ('open', 'full')) "
        "AS open_programs, "
        "(SELECT COALESCE(SUM(i.total_cents - COALESCE(p.paid_cents, 0)), 0) "
        "FROM invoices i LEFT JOIN (SELECT invoice_code, SUM(amount_cents) AS paid_cents "
        "FROM invoice_payments GROUP BY invoice_code) p ON p.invoice_code = i.code "
        "WHERE i.status = 'issued') AS outstanding_invoice_cents, "
        "(SELECT COUNT(*) FROM invoices i "
        "LEFT JOIN (SELECT invoice_code, SUM(amount_cents) AS paid_cents "
        "FROM invoice_payments GROUP BY invoice_code) p ON p.invoice_code = i.code "
        "WHERE i.status = 'issued' AND i.due_on < date('now') "
        "AND i.total_cents > COALESCE(p.paid_cents, 0)) AS overdue_invoices, "
        "(SELECT COALESCE(SUM(balance_minutes), 0) FROM credit_accounts) "
        "AS credit_minutes_total",
    )


def staffing_counts(store: Store) -> dict[str, int]:
    """Headline staffing figures, one set-based query.

    Shared by metrics and health, like ``safety_counts``: shifts currently
    active, handovers still open, swaps awaiting a decision, staff on
    call right now, and sites understaffed today (UTC) against their
    configured minimums — the same distinct-staff, live-status counting
    as the coverage report, evaluated for the current date in SQL.
    """
    return _counts(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM shifts WHERE status = 'active') AS active_shifts, "
        "(SELECT COUNT(*) FROM handovers WHERE status = 'open') AS open_handovers, "
        "(SELECT COUNT(*) FROM swap_requests WHERE status = 'pending') AS pending_swaps, "
        "(SELECT COUNT(DISTINCT staff_code) FROM shifts WHERE shift_kind = 'on-call' "
        "AND status IN ('scheduled', 'active') "
        "AND starts_at <= strftime('%Y-%m-%dT%H:%M:%SZ', 'now') "
        "AND ends_at > strftime('%Y-%m-%dT%H:%M:%SZ', 'now')) AS on_call_now, "
        "(SELECT COUNT(DISTINCT r.site_code) FROM site_staffing_requirements r "
        "WHERE r.min_staff > (SELECT COUNT(DISTINCT s.staff_code) FROM shifts s "
        "WHERE s.site_code = r.site_code AND s.shift_kind = r.shift_kind "
        "AND s.status IN ('scheduled', 'active', 'completed') "
        "AND s.starts_at < date('now', '+1 day') || 'T00:00:00Z' "
        "AND s.ends_at > date('now') || 'T00:00:00Z')) AS understaffed_sites_today",
    )


def pipeline_counts(store: Store) -> dict[str, int]:
    """Headline pipeline/outbox figures, one set-based query.

    Shared by metrics and health, like ``staffing_counts``: jobs queued,
    running, and failed, queued jobs blocked on unfinished dependencies,
    notifications pending/failed/suppressed, and active configs, all as
    one literal statement.
    """
    return _counts(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM pipeline_jobs WHERE status = 'queued') "
        "AS queued_jobs, "
        "(SELECT COUNT(*) FROM pipeline_jobs WHERE status = 'running') "
        "AS running_jobs, "
        "(SELECT COUNT(*) FROM pipeline_jobs WHERE status = 'failed') "
        "AS failed_jobs, "
        "(SELECT COUNT(*) FROM notifications WHERE status = 'pending') "
        "AS pending_notifications, "
        "(SELECT COUNT(*) FROM notifications WHERE status = 'failed') "
        "AS failed_notifications, "
        "(SELECT COUNT(*) FROM notifications WHERE status = 'suppressed') "
        "AS suppressed_notifications, "
        "(SELECT COUNT(*) FROM instrument_configs WHERE status = 'active') "
        "AS active_configs, "
        "(SELECT COUNT(DISTINCT j.code) FROM pipeline_jobs j "
        "JOIN job_dependencies d ON d.job_code = j.code "
        "JOIN pipeline_jobs dep ON dep.code = d.depends_on_code "
        "WHERE j.status = 'queued' AND dep.status != 'succeeded') "
        "AS blocked_jobs",
    )


def tac_counts(store: Store) -> dict[str, int]:
    """Headline TAC/LTP/data-rights figures, one set-based query.

    Shared by metrics and health: active panels, assignments still
    owed and overdue (derived against today, UTC), draft
    recommendations awaiting finalisation, active long-term programs,
    extension requests pending a segregated decision, and products
    still under embargo.
    """
    return _counts(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM tac_panels WHERE status = 'active') AS active_panels, "
        "(SELECT COUNT(*) FROM review_assignments WHERE status = 'assigned') "
        "AS assigned_reviews, "
        "(SELECT COUNT(*) FROM review_assignments WHERE status = 'assigned' "
        "AND due_on < date('now')) AS overdue_assignments, "
        "(SELECT COUNT(*) FROM panel_recommendations WHERE status = 'draft') "
        "AS draft_recommendations, "
        "(SELECT COUNT(*) FROM research_programs WHERE status = 'active') "
        "AS active_research_programs, "
        "(SELECT COUNT(*) FROM data_rights_extensions WHERE status = 'pending') "
        "AS pending_extensions, "
        "(SELECT COUNT(*) FROM data_products WHERE status != 'withdrawn' "
        "AND proprietary_until IS NOT NULL AND proprietary_until >= date('now')) "
        "AS embargoed_products",
    )


def engineering_counts(store: Store) -> dict[str, int]:
    """Headline engineering figures, one set-based query plus staleness.

    Shared by metrics and health: unresolved alerts (open, acknowledged,
    and critical among them), telemetry channels stale right now (no
    reading within three sampling periods), active pointing models,
    and accepted detector characterisations.
    """
    counts = _counts(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM alerts WHERE status = 'open') AS open_alerts, "
        "(SELECT COUNT(*) FROM alerts WHERE status = 'acknowledged') "
        "AS acknowledged_alerts, "
        "(SELECT COUNT(*) FROM alerts WHERE severity = 'crit' "
        "AND status IN ('open', 'acknowledged')) AS unresolved_critical_alerts, "
        "(SELECT COUNT(*) FROM pointing_models WHERE status = 'active') "
        "AS active_pointing_models, "
        "(SELECT COUNT(*) FROM detector_characterisations "
        "WHERE status = 'accepted') AS accepted_detector_characterisations, "
        "(SELECT COUNT(*) FROM telemetry_readings) AS telemetry_readings",
    )
    stale = stale_channels(store, limit=1)["stale_count"]
    assert isinstance(stale, int)  # noqa: S101 - report contract
    counts["stale_telemetry_channels"] = stale
    return counts


def survey_counts(store: Store) -> dict[str, int]:
    """Headline survey/transient figures, one set-based query.

    Shared by metrics and health: active survey fields and programs,
    scheduled visits still to execute, open transients (new, triaged,
    or following), follow-ups pending a decision (requested and not
    yet expired), approved follow-ups awaiting scheduling, and
    requested/approved follow-ups already past expiry (derived).
    """
    return _counts(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM survey_fields WHERE status = 'active') "
        "AS active_survey_fields, "
        "(SELECT COUNT(*) FROM survey_programs WHERE status = 'active') "
        "AS active_survey_programs, "
        "(SELECT COUNT(*) FROM survey_visits WHERE status = 'scheduled') "
        "AS scheduled_survey_visits, "
        "(SELECT COUNT(*) FROM transient_events "
        "WHERE status IN ('new', 'triaged', 'following')) AS open_transients, "
        "(SELECT COUNT(*) FROM followup_requests WHERE status = 'requested' "
        "AND expires_at > strftime('%Y-%m-%dT%H:%M:%SZ', 'now')) "
        "AS pending_followups, "
        "(SELECT COUNT(*) FROM followup_requests WHERE status = 'approved' "
        "AND expires_at > strftime('%Y-%m-%dT%H:%M:%SZ', 'now')) "
        "AS approved_followups, "
        "(SELECT COUNT(*) FROM followup_requests "
        "WHERE status IN ('requested', 'approved') "
        "AND expires_at <= strftime('%Y-%m-%dT%H:%M:%SZ', 'now')) "
        "AS expired_followups",
    )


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
    return _counts(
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
    return _counts(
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
    counts = _counts(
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
    return _counts(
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
    return _counts(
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
    counts = _counts(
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
    return _counts(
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


def summary_counts(store: Store) -> dict[str, object]:
    """The headline summaries metrics and health both report."""
    return {
        "safety": safety_counts(store),
        "billing": billing_counts(store),
        "staffing": staffing_counts(store),
        "pipeline": pipeline_counts(store),
        "tac": tac_counts(store),
        "engineering": engineering_counts(store),
        "surveys": survey_counts(store),
        "funding": funding_counts(store),
        "releases": release_counts(store),
        "preservation": preservation_counts(store),
        "facilities": facility_counts(store),
        "optics": optics_counts(store),
        "publications": publication_counts(store),
        "vo": vo_counts(store),
        "exoplanets": exoplanet_counts(store),
        "spectroscopy": spectroscopy_counts(store),
    }


def metrics(store: Store) -> dict[str, object]:
    # One literal by-status query per entity (sql_literals), so no
    # table name is interpolated; each is an indexed GROUP BY status.
    by_status: dict[str, dict[str, int]] = {label: {} for label, _t, _c in ENTITIES}
    for label, _table, _count in ENTITIES:
        for row in store.query(STATUS_COUNTS_SQL[label]):
            by_status[label][str(row["status"])] = int(row["n"])
    totals = store.query_one(
        "SELECT (SELECT COUNT(*) FROM reviews) AS reviews, "
        "(SELECT COUNT(*) FROM audit_log) AS audit_entries, "
        "(SELECT COALESCE(SUM(used_bytes), 0) FROM archive_locations) AS archive_used_bytes, "
        "(SELECT COALESCE(SUM(capacity_bytes), 0) FROM archive_locations) "
        "AS archive_capacity_bytes"
    )
    return {
        "by_status": by_status,
        "totals": {label: sum(counts.values()) for label, counts in by_status.items()},
        "reviews": int(totals["reviews"]) if totals else 0,
        "audit_entries": int(totals["audit_entries"]) if totals else 0,
        "archive_used_bytes": int(totals["archive_used_bytes"]) if totals else 0,
        "archive_capacity_bytes": int(totals["archive_capacity_bytes"]) if totals else 0,
        **summary_counts(store),
    }
