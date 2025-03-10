"""Migration data, version 16: preservation, fixity, media migration.

A preservation policy states how often copies are fixity-checked, how
old archive media may get before refresh, and how many copies each
assigned product must hold. ``data_products.preservation_policy_code``
assigns a product to at most one policy; unassigned archived products
are reported separately by the compliance report, never silently
judged against a policy nobody chose.

``product_copies`` is the copy ledger. Every archived product has
exactly one ``primary`` copy at its archive location (a partial unique
index enforces it); its bytes are the ones archiving already charged
to that location's ``used_bytes``. ``replica`` and ``offsite`` copies
charge their own location the product's size again, transactionally,
so ``used_bytes`` always equals archived primary bytes plus
non-primary copy bytes at the location. Each copy snapshots the
product's size and SHA-256 at registration so a later product-row edit
is a detectable fixity mismatch, not a silent rewrite of history.
Migration 16 backfills a primary copy (``created_by`` =
``migration-16``, fixity ``unknown``) for every product archived
before copies existed, at its recorded location and archived-at
stamp; ``used_bytes`` does not change because those bytes were
already counted.

A fixity audit records one run against one policy: copies due (never
checked, or last checked longer ago than the policy interval) are
verified metadata-only, or against real files under ``root_path``
when one is given (``root_path`` NULL is the metadata-only audit).
A media migration moves every copy record from one location to
another in resumable batches; ``planned_*`` is the snapshot at plan
time, ``*_moved`` the persisted progress, and the executor must
differ from the planner. Append-only: released migrations are never
edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

_POLICY_STATUSES = "'active', 'retired'"
_COPY_ROLES = "'primary', 'replica', 'offsite'"
_FIXITY_STATUSES = "'unknown', 'ok', 'mismatch', 'missing'"
_AUDIT_STATUSES = "'running', 'completed', 'failed'"
_MIGRATION_STATUSES = "'planned', 'running', 'completed', 'failed', 'cancelled'"

# Code-keyed tables in this migration share the notes/timestamp tail.
_TAIL = ("notes TEXT NOT NULL DEFAULT ''", "created_at TEXT NOT NULL", "updated_at TEXT NOT NULL")


def _table(name: str, columns: tuple[str, ...], *checks: str) -> str:
    """One CREATE TABLE with the notes/timestamp tail."""
    body = ", ".join((*columns, *_TAIL, *checks))
    return f"CREATE TABLE {name} ({body})"


PRESERVATION_MIGRATIONS: tuple[Migration, ...] = (
    (
        16,
        (
            _table(
                "preservation_policies",
                (
                    "code TEXT PRIMARY KEY",
                    "name TEXT NOT NULL",
                    "fixity_interval_days INTEGER NOT NULL",
                    "media_refresh_years INTEGER NOT NULL",
                    "copies_required INTEGER NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'active'",
                ),
                f"CHECK (status IN ({_POLICY_STATUSES}))",
                "CHECK (fixity_interval_days BETWEEN 1 AND 3650)",
                "CHECK (media_refresh_years BETWEEN 1 AND 100)",
                "CHECK (copies_required BETWEEN 1 AND 100)",
            ),
            "CREATE INDEX preservation_policies_status_idx "
            "ON preservation_policies(status, code)",
            "ALTER TABLE data_products ADD COLUMN preservation_policy_code "
            "TEXT REFERENCES preservation_policies(code)",
            "CREATE INDEX data_products_policy_idx "
            "ON data_products(preservation_policy_code, status, code)",
            _table(
                "product_copies",
                (
                    "id INTEGER PRIMARY KEY AUTOINCREMENT",
                    "product_code TEXT NOT NULL REFERENCES data_products(code)",
                    "archive_location_code TEXT NOT NULL " "REFERENCES archive_locations(code)",
                    "copy_role TEXT NOT NULL",
                    "size_bytes INTEGER NOT NULL",
                    "checksum_sha256 TEXT NOT NULL",
                    "fixity_status TEXT NOT NULL DEFAULT 'unknown'",
                    "last_fixity_check_at TEXT",
                    "created_by TEXT NOT NULL",
                ),
                "UNIQUE (product_code, archive_location_code)",
                f"CHECK (copy_role IN ({_COPY_ROLES}))",
                f"CHECK (fixity_status IN ({_FIXITY_STATUSES}))",
                "CHECK (size_bytes >= 0)",
                "CHECK ((fixity_status = 'unknown') = (last_fixity_check_at IS NULL))",
            ),
            "CREATE UNIQUE INDEX product_copies_primary_idx "
            "ON product_copies(product_code) WHERE copy_role = 'primary'",
            "CREATE INDEX product_copies_location_idx "
            "ON product_copies(archive_location_code, product_code)",
            "CREATE INDEX product_copies_fixity_idx "
            "ON product_copies(fixity_status, last_fixity_check_at, id)",
            _table(
                "fixity_audits",
                (
                    "code TEXT PRIMARY KEY",
                    "policy_code TEXT NOT NULL REFERENCES preservation_policies(code)",
                    "status TEXT NOT NULL DEFAULT 'running'",
                    "root_path TEXT",
                    "started_by TEXT NOT NULL",
                    "started_at TEXT NOT NULL",
                    "finished_at TEXT",
                    "checked_count INTEGER NOT NULL DEFAULT 0",
                    "ok_count INTEGER NOT NULL DEFAULT 0",
                    "mismatch_count INTEGER NOT NULL DEFAULT 0",
                    "missing_count INTEGER NOT NULL DEFAULT 0",
                ),
                f"CHECK (status IN ({_AUDIT_STATUSES}))",
                "CHECK (checked_count >= 0 AND ok_count >= 0)",
                "CHECK (mismatch_count >= 0 AND missing_count >= 0)",
                "CHECK (checked_count = ok_count + mismatch_count + missing_count)",
                "CHECK ((status = 'running') = (finished_at IS NULL))",
            ),
            "CREATE INDEX fixity_audits_policy_idx ON fixity_audits(policy_code, code)",
            "CREATE INDEX fixity_audits_status_idx ON fixity_audits(status, code)",
            _table(
                "media_migrations",
                (
                    "code TEXT PRIMARY KEY",
                    "from_location_code TEXT NOT NULL " "REFERENCES archive_locations(code)",
                    "to_location_code TEXT NOT NULL REFERENCES archive_locations(code)",
                    "policy_code TEXT REFERENCES preservation_policies(code)",
                    "status TEXT NOT NULL DEFAULT 'planned'",
                    "planned_copies INTEGER NOT NULL DEFAULT 0",
                    "planned_bytes INTEGER NOT NULL DEFAULT 0",
                    "products_moved INTEGER NOT NULL DEFAULT 0",
                    "bytes_moved INTEGER NOT NULL DEFAULT 0",
                    "planned_by TEXT NOT NULL",
                    "executed_by TEXT",
                    "failure_reason TEXT NOT NULL DEFAULT ''",
                    "started_at TEXT",
                    "finished_at TEXT",
                ),
                f"CHECK (status IN ({_MIGRATION_STATUSES}))",
                "CHECK (from_location_code != to_location_code)",
                "CHECK (planned_copies >= 0 AND planned_bytes >= 0)",
                "CHECK (products_moved >= 0 AND bytes_moved >= 0)",
                "CHECK (status != 'completed' OR finished_at IS NOT NULL)",
            ),
            "CREATE INDEX media_migrations_status_idx ON media_migrations(status, code)",
            "CREATE INDEX media_migrations_from_idx "
            "ON media_migrations(from_location_code, status, code)",
            # Backfill: one primary copy per already-archived product.
            # Its bytes are already in the location's used_bytes, so no
            # capacity accounting changes here.
            "INSERT INTO product_copies(product_code, archive_location_code, "
            "copy_role, size_bytes, checksum_sha256, fixity_status, "
            "last_fixity_check_at, created_by, notes, created_at, updated_at) "
            "SELECT code, archive_location_code, 'primary', size_bytes, "
            "checksum_sha256, 'unknown', NULL, 'migration-16', '', "
            "COALESCE(archived_at, created_at), COALESCE(archived_at, created_at) "
            "FROM data_products "
            "WHERE status = 'archived' AND archive_location_code IS NOT NULL",
        ),
    ),
)
