"""Migration data, version 14: grants, budgets, and partner agreements.

Funding sources fund grants held by a PI at an institution; a grant's
budget is one line per declared category summing to at most the award
total (the sum rule is transactional domain logic, re-read under the
write lock, so it has no CHECK). Expenditures reference their grant
and budget category by name: the category vocabulary is CHECKed here
and the matching budget line's existence is a domain rule, because a
composite foreign key would need the budget line's surrogate id in
every expenditure spelling. Partner agreements guarantee telescope
minutes per observing cycle to an institution; in-kind contributions
and grant milestones hang off agreements and grants respectively.

Money columns are exact integer cents with positivity CHECKs as the
backstop behind domain validation. ``overdue`` milestones and
date-expired agreements are derived in reads, never stored, so their
status CHECKs list only stored values. Append-only: released
migrations are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

_SOURCE_KINDS = "'government', 'foundation', 'industry', 'internal', 'in-kind'"
_CATEGORIES = "'personnel', 'equipment', 'travel', 'computing', 'operations', 'overhead', 'other'"
_AGREEMENT_KINDS = "'mou', 'data-sharing', 'facility-access', 'joint-program'"

# Every table in this migration shares the notes/timestamp tail;
# declaring it once keeps the seven definitions about what differs.
_TAIL = ("notes TEXT NOT NULL DEFAULT ''", "created_at TEXT NOT NULL", "updated_at TEXT NOT NULL")


def _table(name: str, columns: tuple[str, ...], *checks: str) -> str:
    """One CREATE TABLE from column definitions and CHECK clauses."""
    body = ", ".join((*columns, *_TAIL, *checks))
    return f"CREATE TABLE {name} ({body})"


GRANT_MIGRATIONS: tuple[Migration, ...] = (
    (
        14,
        (
            _table(
                "funding_sources",
                (
                    "code TEXT PRIMARY KEY",
                    "name TEXT NOT NULL",
                    "kind TEXT NOT NULL",
                    "contact_email TEXT NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'active'",
                ),
                f"CHECK (kind IN ({_SOURCE_KINDS}))",
                "CHECK (status IN ('active', 'closed'))",
            ),
            "CREATE INDEX funding_sources_status_idx ON funding_sources(status, kind, code)",
            _table(
                "grants",
                (
                    "code TEXT PRIMARY KEY",
                    "source_code TEXT NOT NULL REFERENCES funding_sources(code)",
                    "title TEXT NOT NULL",
                    "pi_code TEXT NOT NULL REFERENCES investigators(code)",
                    "institution_code TEXT NOT NULL REFERENCES institutions(code)",
                    "total_amount_cents INTEGER NOT NULL",
                    "starts_on TEXT NOT NULL",
                    "ends_on TEXT NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'draft'",
                    "overhead_bps INTEGER NOT NULL DEFAULT 0",
                    "reporting_cadence_months INTEGER NOT NULL DEFAULT 12",
                    "completion_override_reason TEXT NOT NULL DEFAULT ''",
                ),
                "CHECK (total_amount_cents > 0)",
                "CHECK (ends_on >= starts_on)",
                "CHECK (status IN ('draft', 'active', 'completed', 'terminated'))",
                "CHECK (overhead_bps BETWEEN 0 AND 10000)",
                "CHECK (reporting_cadence_months BETWEEN 1 AND 60)",
            ),
            "CREATE INDEX grants_source_idx ON grants(source_code, status, code)",
            "CREATE INDEX grants_institution_idx ON grants(institution_code, status, code)",
            "CREATE INDEX grants_pi_idx ON grants(pi_code, status, code)",
            "CREATE INDEX grants_status_idx ON grants(status, ends_on, code)",
            _table(
                "grant_budget_lines",
                (
                    "id INTEGER PRIMARY KEY AUTOINCREMENT",
                    "grant_code TEXT NOT NULL REFERENCES grants(code)",
                    "category TEXT NOT NULL",
                    "allocated_cents INTEGER NOT NULL",
                ),
                "UNIQUE (grant_code, category)",
                f"CHECK (category IN ({_CATEGORIES}))",
                "CHECK (allocated_cents >= 0)",
            ),
            "CREATE INDEX grant_budget_lines_grant_idx "
            "ON grant_budget_lines(grant_code, category)",
            _table(
                "expenditures",
                (
                    "code TEXT PRIMARY KEY",
                    "grant_code TEXT NOT NULL REFERENCES grants(code)",
                    "category TEXT NOT NULL",
                    "amount_cents INTEGER NOT NULL",
                    "spent_on TEXT NOT NULL",
                    "payee TEXT NOT NULL",
                    "description TEXT NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'recorded'",
                    "recorded_by TEXT NOT NULL",
                    "approved_by TEXT",
                    "decided_at TEXT",
                    "rejection_reason TEXT NOT NULL DEFAULT ''",
                    "reimbursed_by TEXT",
                    "reimbursed_at TEXT",
                    "period_override_reason TEXT NOT NULL DEFAULT ''",
                ),
                f"CHECK (category IN ({_CATEGORIES}))",
                "CHECK (amount_cents > 0)",
                "CHECK (status IN ('recorded', 'approved', 'rejected', 'reimbursed'))",
                "CHECK (status NOT IN ('approved', 'reimbursed') OR approved_by IS NOT NULL)",
                "CHECK (status != 'rejected' OR rejection_reason != '')",
                "CHECK (status != 'reimbursed' OR reimbursed_at IS NOT NULL)",
            ),
            "CREATE INDEX expenditures_grant_idx "
            "ON expenditures(grant_code, category, status, code)",
            "CREATE INDEX expenditures_status_idx ON expenditures(status, spent_on, code)",
            _table(
                "partner_agreements",
                (
                    "code TEXT PRIMARY KEY",
                    "institution_code TEXT NOT NULL REFERENCES institutions(code)",
                    "kind TEXT NOT NULL",
                    "starts_on TEXT NOT NULL",
                    "ends_on TEXT NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'draft'",
                    "guaranteed_minutes_per_cycle INTEGER NOT NULL DEFAULT 0",
                    "credit_terms TEXT NOT NULL DEFAULT ''",
                ),
                f"CHECK (kind IN ({_AGREEMENT_KINDS}))",
                "CHECK (ends_on >= starts_on)",
                "CHECK (status IN ('draft', 'active', 'expired', 'terminated'))",
                "CHECK (guaranteed_minutes_per_cycle >= 0)",
            ),
            "CREATE INDEX partner_agreements_institution_idx "
            "ON partner_agreements(institution_code, status, code)",
            "CREATE INDEX partner_agreements_status_idx "
            "ON partner_agreements(status, ends_on, code)",
            _table(
                "inkind_contributions",
                (
                    "code TEXT PRIMARY KEY",
                    "agreement_code TEXT NOT NULL REFERENCES partner_agreements(code)",
                    "description TEXT NOT NULL",
                    "valued_cents INTEGER NOT NULL",
                    "contributed_on TEXT NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'pledged'",
                    "recorded_by TEXT NOT NULL",
                    "received_at TEXT",
                    "verified_by TEXT",
                    "verified_at TEXT",
                ),
                "CHECK (valued_cents > 0)",
                "CHECK (status IN ('pledged', 'received', 'verified'))",
                "CHECK (status != 'verified' OR verified_by IS NOT NULL)",
            ),
            "CREATE INDEX inkind_contributions_agreement_idx "
            "ON inkind_contributions(agreement_code, status, code)",
            _table(
                "grant_milestones",
                (
                    "code TEXT PRIMARY KEY",
                    "grant_code TEXT NOT NULL REFERENCES grants(code)",
                    "title TEXT NOT NULL",
                    "due_on TEXT NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'pending'",
                    "evidence_reference TEXT NOT NULL DEFAULT ''",
                    "submitted_at TEXT",
                    "accepted_by TEXT",
                    "accepted_at TEXT",
                ),
                "CHECK (status IN ('pending', 'submitted', 'accepted'))",
                "CHECK (status NOT IN ('submitted', 'accepted') OR evidence_reference != '')",
                "CHECK (status != 'accepted' OR accepted_by IS NOT NULL)",
            ),
            "CREATE INDEX grant_milestones_grant_idx "
            "ON grant_milestones(grant_code, status, due_on, code)",
            "CREATE INDEX grant_milestones_due_idx ON grant_milestones(status, due_on, code)",
        ),
    ),
)
