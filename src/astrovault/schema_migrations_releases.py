"""Migration data, version 15: data releases and citizen science.

A data release groups validated/archived products for publication.
Its item set is mutable only in draft; freezing locks it, and the
manifest checksum stored at publication is recomputed from the items
(sorted by product code, with each product's checksum and byte size)
whenever verification runs, so tampering with a product row after
publication is detectable. ``doi`` is a DOI-shaped identifier recorded
for citation; Astrovault never registers it.

A classification project declares its answer vocabulary in
``classification_options`` (one row per option, unique per project).
Subjects belong to a project and may reference the product they were
cut from; composite foreign keys tie a subject's gold, consensus, and
expert answers — and every classification's answer — to that project's
own option rows, so an answer from another project's vocabulary
cannot be stored even by direct SQL. A classification is unique per
(subject, classifier): one volunteer, one vote, weighted by the
recorded integer weight. Subject status, classification count, and
consensus fields are derived by the domain on every classification
and stored for set-based reporting. Append-only: released migrations
are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

_RELEASE_STATUSES = "'draft', 'frozen', 'published', 'withdrawn'"
_PROJECT_STATUSES = "'draft', 'active', 'paused', 'completed'"
_SUBJECT_STATUSES = (
    "'unclassified', 'in-progress', 'consensus', 'retired-no-consensus', 'expert-resolved'"
)

# Code-keyed tables in this migration share the notes/timestamp tail.
_TAIL = ("notes TEXT NOT NULL DEFAULT ''", "created_at TEXT NOT NULL", "updated_at TEXT NOT NULL")


def _table(name: str, columns: tuple[str, ...], *checks: str, tail: bool = True) -> str:
    """One CREATE TABLE; ``tail`` adds the notes/timestamp columns."""
    body = ", ".join((*columns, *(_TAIL if tail else ()), *checks))
    return f"CREATE TABLE {name} ({body})"


RELEASE_MIGRATIONS: tuple[Migration, ...] = (
    (
        15,
        (
            _table(
                "data_releases",
                (
                    "code TEXT PRIMARY KEY",
                    "name TEXT NOT NULL",
                    "version_label TEXT NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'draft'",
                    "description TEXT NOT NULL DEFAULT ''",
                    "doi TEXT",
                    "published_on TEXT",
                    "published_by TEXT",
                    "frozen_at TEXT",
                    "frozen_by TEXT",
                    "manifest_sha256 TEXT",
                    "withdrawn_by TEXT",
                    "withdrawn_at TEXT",
                    "withdrawal_reason TEXT NOT NULL DEFAULT ''",
                ),
                f"CHECK (status IN ({_RELEASE_STATUSES}))",
                "CHECK (status != 'published' OR published_on IS NOT NULL)",
                "CHECK (status != 'published' OR manifest_sha256 IS NOT NULL)",
                "CHECK (status NOT IN ('frozen', 'published') OR frozen_at IS NOT NULL)",
            ),
            "CREATE INDEX data_releases_status_idx ON data_releases(status, code)",
            _table(
                "release_items",
                (
                    "release_code TEXT NOT NULL REFERENCES data_releases(code)",
                    "product_code TEXT NOT NULL REFERENCES data_products(code)",
                    "added_by TEXT NOT NULL",
                    "added_at TEXT NOT NULL",
                ),
                "PRIMARY KEY (release_code, product_code)",
                tail=False,
            ),
            "CREATE INDEX release_items_product_idx ON release_items(product_code, release_code)",
            _table(
                "classification_projects",
                (
                    "code TEXT PRIMARY KEY",
                    "name TEXT NOT NULL",
                    "release_code TEXT REFERENCES data_releases(code)",
                    "source_description TEXT NOT NULL",
                    "question TEXT NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'draft'",
                    "retirement_count INTEGER NOT NULL DEFAULT 5",
                    "consensus_threshold_bps INTEGER NOT NULL DEFAULT 6667",
                ),
                f"CHECK (status IN ({_PROJECT_STATUSES}))",
                "CHECK (retirement_count BETWEEN 1 AND 1000)",
                "CHECK (consensus_threshold_bps BETWEEN 1 AND 10000)",
            ),
            "CREATE INDEX classification_projects_status_idx "
            "ON classification_projects(status, code)",
            "CREATE INDEX classification_projects_release_idx "
            "ON classification_projects(release_code, code)",
            _table(
                "classification_options",
                (
                    "id INTEGER PRIMARY KEY AUTOINCREMENT",
                    "project_code TEXT NOT NULL REFERENCES classification_projects(code)",
                    "option_code TEXT NOT NULL",
                    "label TEXT NOT NULL",
                    "sort_order INTEGER NOT NULL DEFAULT 0",
                ),
                "UNIQUE (project_code, option_code)",
                "CHECK (sort_order >= 0)",
            ),
            "CREATE INDEX classification_options_project_idx "
            "ON classification_options(project_code, sort_order, option_code)",
            _table(
                "classification_subjects",
                (
                    "code TEXT PRIMARY KEY",
                    "project_code TEXT NOT NULL REFERENCES classification_projects(code)",
                    "product_code TEXT REFERENCES data_products(code)",
                    "image_reference TEXT NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'unclassified'",
                    "is_gold INTEGER NOT NULL DEFAULT 0",
                    "gold_answer TEXT",
                    "consensus_answer TEXT",
                    "consensus_bps INTEGER NOT NULL DEFAULT 0",
                    "classification_count INTEGER NOT NULL DEFAULT 0",
                    "expert_answer TEXT",
                    "expert_actor TEXT",
                    "expert_resolved_at TEXT",
                    "created_by TEXT NOT NULL",
                ),
                f"CHECK (status IN ({_SUBJECT_STATUSES}))",
                "CHECK (is_gold IN (0, 1))",
                "CHECK ((is_gold = 1) = (gold_answer IS NOT NULL))",
                "CHECK (consensus_bps BETWEEN 0 AND 10000)",
                "CHECK (classification_count >= 0)",
                "CHECK (status != 'consensus' OR consensus_answer IS NOT NULL)",
                "CHECK (status != 'expert-resolved' OR expert_answer IS NOT NULL)",
                "CHECK (status != 'expert-resolved' OR expert_actor IS NOT NULL)",
                "UNIQUE (code, project_code)",
                "FOREIGN KEY (project_code, gold_answer) "
                "REFERENCES classification_options(project_code, option_code)",
                "FOREIGN KEY (project_code, consensus_answer) "
                "REFERENCES classification_options(project_code, option_code)",
                "FOREIGN KEY (project_code, expert_answer) "
                "REFERENCES classification_options(project_code, option_code)",
            ),
            "CREATE INDEX classification_subjects_project_idx "
            "ON classification_subjects(project_code, status, code)",
            "CREATE INDEX classification_subjects_status_idx "
            "ON classification_subjects(status, project_code, code)",
            "CREATE INDEX classification_subjects_product_idx "
            "ON classification_subjects(product_code, code)",
            _table(
                "classifications",
                (
                    "id INTEGER PRIMARY KEY AUTOINCREMENT",
                    "subject_code TEXT NOT NULL",
                    "project_code TEXT NOT NULL",
                    "classifier_id TEXT NOT NULL",
                    "answer_option TEXT NOT NULL",
                    "weight INTEGER NOT NULL DEFAULT 1",
                    "recorded_by TEXT NOT NULL",
                ),
                "UNIQUE (subject_code, classifier_id)",
                "CHECK (weight BETWEEN 1 AND 100)",
                "FOREIGN KEY (subject_code, project_code) "
                "REFERENCES classification_subjects(code, project_code)",
                "FOREIGN KEY (project_code, answer_option) "
                "REFERENCES classification_options(project_code, option_code)",
            ),
            "CREATE INDEX classifications_subject_idx ON classifications(subject_code, id)",
            "CREATE INDEX classifications_classifier_idx "
            "ON classifications(classifier_id, project_code, id)",
            "CREATE INDEX classifications_project_idx "
            "ON classifications(project_code, answer_option, id)",
        ),
    ),
)
