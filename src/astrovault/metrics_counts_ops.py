"""Headline operational counts: billing, staffing, pipeline, TAC,
engineering, and surveys.

Split from ``metrics`` at the section seam. Each function is one
set-based query shared by metrics and health, so the two surfaces
cannot disagree about a headline figure; no table is loaded into
Python and no query runs per row.

Operations counts are backlog instruments
----------------------------------------
The operations sections count what is waiting, overdue, or
stuck: pending approvals, unassigned work, expiring grants.
Each count exists because an operator acts differently when it
is nonzero, and the section docstrings say what the action is.
A count nobody acts on does not belong here; it belongs in a
report someone runs deliberately. That discipline keeps the
metrics surface short enough to read whole, which is the only
way a glanceable surface stays glanceable as the system grows.

Set-based, always
-----------------
Every count is a scalar subquery in one statement per section.
Loading rows into Python to count them would make the metrics
endpoint's cost proportional to the data it merely summarises,
and would eventually make health checks the slowest query in
the system. The statements are read-only, and their shape --
one statement, named columns -- is what the Prometheus renderer
and the JSON summary share.

Definitions live with the counts
-------------------------------
What counts as overdue, pending, or stuck is defined in the
section that counts it, in words, beside the statement. A
backlog number whose definition lives in a dashboard query
somewhere else will drift from the system's own understanding;
here the definition and the count are one reviewed unit, and
changing either changes both visibly.

Backlog counts have owners
--------------------------
Each operations count corresponds to work some role can clear,
which is why it is on the glanceable surface. A count with no
owner is trivia; a count with an owner is a prompt.
"""




from __future__ import annotations

from astrovault.store import Store
from astrovault.telemetry_reports import stale_channels


def counts_row(store: Store, sql: str) -> dict[str, int]:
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
    return counts_row(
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
    return counts_row(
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
    return counts_row(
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
    return counts_row(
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
    counts = counts_row(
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
    return counts_row(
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
