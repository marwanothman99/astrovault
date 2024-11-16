"""Migration data, version 11: TAC panels, long-term programs, data rights.

Time Allocation Committee panels are scoped to one observing cycle and,
optionally, one science category (NULL means every category in the
cycle). Panel membership and declared conflicts are pair/child tables;
review assignments reference the review that satisfied them once
completed, and a partial unique index keeps at most one live
(assigned or completed) assignment per proposal/reviewer pair while a
declined assignment frees the pair for reassignment. Panel
recommendations carry a rank unique within their panel. Long-term
research programs are code-keyed and proposals link to them optionally.
Cycles gain the default proprietary period in whole months, and
data-rights extensions record the embargo they moved. Append-only:
released migrations are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

_CATEGORIES = (
    "'exoplanets', 'stellar', 'galactic', 'extragalactic', 'cosmology', "
    "'solar-system', 'transients', 'gravitational-waves'"
)

TAC_MIGRATIONS: tuple[Migration, ...] = (
    (
        11,
        (
            """
            CREATE TABLE research_programs (
                code TEXT PRIMARY KEY,
                pi_code TEXT NOT NULL REFERENCES investigators(code),
                title TEXT NOT NULL,
                total_requested_minutes INTEGER NOT NULL,
                cycles_span INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (total_requested_minutes > 0),
                CHECK (cycles_span BETWEEN 1 AND 20),
                CHECK (status IN ('active', 'completed', 'terminated'))
            )
            """,
            "CREATE INDEX research_programs_pi_idx " "ON research_programs(pi_code, status)",
            "ALTER TABLE proposals ADD COLUMN program_code "
            "TEXT REFERENCES research_programs(code)",
            "CREATE INDEX proposals_program_idx ON proposals(program_code, status)",
            "ALTER TABLE observing_cycles ADD COLUMN proprietary_months "
            "INTEGER NOT NULL DEFAULT 12 CHECK (proprietary_months BETWEEN 0 AND 120)",
            """
            CREATE TABLE tac_panels (
                code TEXT PRIMARY KEY,
                cycle_code TEXT NOT NULL REFERENCES observing_cycles(code),
                name TEXT NOT NULL,
                science_category TEXT,
                chair_code TEXT NOT NULL REFERENCES investigators(code),
                status TEXT NOT NULL DEFAULT 'forming',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('forming', 'active', 'dissolved')),
                CHECK (science_category IS NULL OR science_category IN
                    ("""
            + _CATEGORIES
            + """))
            )
            """,
            "CREATE INDEX tac_panels_cycle_idx "
            "ON tac_panels(cycle_code, science_category, status)",
            """
            CREATE TABLE panel_members (
                panel_code TEXT NOT NULL REFERENCES tac_panels(code),
                investigator_code TEXT NOT NULL REFERENCES investigators(code),
                role TEXT NOT NULL DEFAULT 'member',
                created_at TEXT NOT NULL,
                PRIMARY KEY (panel_code, investigator_code),
                CHECK (role IN ('chair', 'member'))
            )
            """,
            "CREATE UNIQUE INDEX panel_members_one_chair_idx "
            "ON panel_members(panel_code) WHERE role = 'chair'",
            "CREATE INDEX panel_members_person_idx "
            "ON panel_members(investigator_code, panel_code)",
            """
            CREATE TABLE member_conflicts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                panel_code TEXT NOT NULL REFERENCES tac_panels(code),
                investigator_code TEXT NOT NULL REFERENCES investigators(code),
                institution_code TEXT REFERENCES institutions(code),
                proposal_code TEXT REFERENCES proposals(code),
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL,
                CHECK ((institution_code IS NULL) != (proposal_code IS NULL)),
                CHECK (reason != '')
            )
            """,
            "CREATE UNIQUE INDEX member_conflicts_institution_idx "
            "ON member_conflicts(panel_code, investigator_code, institution_code) "
            "WHERE institution_code IS NOT NULL",
            "CREATE UNIQUE INDEX member_conflicts_proposal_idx "
            "ON member_conflicts(panel_code, investigator_code, proposal_code) "
            "WHERE proposal_code IS NOT NULL",
            "CREATE INDEX member_conflicts_panel_idx "
            "ON member_conflicts(panel_code, investigator_code)",
            """
            CREATE TABLE review_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                panel_code TEXT NOT NULL REFERENCES tac_panels(code),
                proposal_code TEXT NOT NULL REFERENCES proposals(code),
                reviewer_code TEXT NOT NULL REFERENCES investigators(code),
                status TEXT NOT NULL DEFAULT 'assigned',
                due_on TEXT NOT NULL,
                review_id INTEGER REFERENCES reviews(id),
                decline_reason TEXT NOT NULL DEFAULT '',
                assigned_by TEXT NOT NULL,
                completed_at TEXT,
                declined_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('assigned', 'completed', 'declined')),
                CHECK (status != 'completed' OR (review_id IS NOT NULL
                       AND completed_at IS NOT NULL)),
                CHECK (status != 'declined' OR (decline_reason != ''
                       AND declined_at IS NOT NULL)),
                CHECK (status = 'completed' OR review_id IS NULL)
            )
            """,
            "CREATE UNIQUE INDEX review_assignments_live_idx "
            "ON review_assignments(proposal_code, reviewer_code) "
            "WHERE status IN ('assigned', 'completed')",
            "CREATE INDEX review_assignments_panel_idx "
            "ON review_assignments(panel_code, status, due_on)",
            "CREATE INDEX review_assignments_reviewer_idx "
            "ON review_assignments(reviewer_code, status, due_on)",
            "CREATE INDEX review_assignments_proposal_idx "
            "ON review_assignments(proposal_code, status)",
            """
            CREATE TABLE panel_recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                panel_code TEXT NOT NULL REFERENCES tac_panels(code),
                proposal_code TEXT NOT NULL REFERENCES proposals(code),
                recommended_minutes INTEGER NOT NULL,
                rank INTEGER NOT NULL,
                rationale TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                finalised_by TEXT,
                finalised_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (panel_code, proposal_code),
                UNIQUE (panel_code, rank),
                CHECK (recommended_minutes >= 0),
                CHECK (rank >= 1),
                CHECK (rationale != ''),
                CHECK (status IN ('draft', 'final')),
                CHECK (status != 'final' OR (finalised_by IS NOT NULL
                       AND finalised_at IS NOT NULL))
            )
            """,
            "CREATE INDEX panel_recommendations_proposal_idx "
            "ON panel_recommendations(proposal_code, status)",
            """
            CREATE TABLE data_rights_extensions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_code TEXT NOT NULL REFERENCES data_products(code),
                requested_by TEXT NOT NULL,
                extension_months INTEGER NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                previous_proprietary_until TEXT NOT NULL,
                new_proprietary_until TEXT,
                decided_by TEXT,
                decision_reason TEXT NOT NULL DEFAULT '',
                decided_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (extension_months BETWEEN 1 AND 60),
                CHECK (reason != ''),
                CHECK (status IN ('pending', 'approved', 'rejected')),
                CHECK (status = 'pending' OR (decided_by IS NOT NULL
                       AND decided_at IS NOT NULL)),
                CHECK (status != 'approved' OR new_proprietary_until IS NOT NULL),
                CHECK (decided_by IS NULL OR decided_by != requested_by)
            )
            """,
            "CREATE INDEX data_rights_extensions_product_idx "
            "ON data_rights_extensions(product_code, status)",
            "CREATE INDEX data_rights_extensions_status_idx "
            "ON data_rights_extensions(status, created_at, id)",
        ),
    ),
)
