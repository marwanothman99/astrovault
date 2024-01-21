"""CLI surface for import/export and backup/restore (declarations only).

Export and backup creation require an actor and are audited even though
they do not change registry data: they copy the whole record out, and the
audit trail should say who did that and when.
"""

from __future__ import annotations

from typing import Any

from astrovault import backup
from astrovault import cli_common as cc
from astrovault.portability_export import export_data
from astrovault.portability_import import import_data
from astrovault.portability_specs import ENTITY_MAP

_ENTITIES_HELP = f"entities: {', '.join(ENTITY_MAP)}"


def register_portability(subparsers: Any) -> None:
    cc.add_command(
        subparsers,
        cc.Command(
            "export",
            "export a JSON bundle (or one entity as CSV) to a file or stdout",
            export_data,
            args=(
                cc.arg("--format", default="json", choices=("json", "csv"), dest="output_format"),
                cc.arg(
                    "--entities", default=None, help=f"comma-separated filter; {_ENTITIES_HELP}"
                ),
                cc.arg("--entity", default=None, help="single entity for CSV export"),
                cc.arg("--output", default=None, help="output file (default: stdout)"),
            ),
            kind="data",
            raw_result=True,
            permission="import",
        ),
    )
    cc.add_command(
        subparsers,
        cc.Command(
            "import",
            "import a JSON bundle or per-entity CSV (all-or-nothing by default)",
            import_data,
            args=(
                cc.arg("path", help="input file, or - for stdin"),
                cc.arg("--format", default="json", choices=("json", "csv"), dest="input_format"),
                cc.arg("--entity", default=None, help="entity for CSV import"),
                cc.arg("--skip-invalid", action="store_true", dest="skip_invalid"),
                cc.arg("--update-existing", action="store_true", dest="update_existing"),
                cc.arg("--dry-run", action="store_true", dest="dry_run"),
            ),
            kind="data",
            raw_result=True,
            permission="import",
        ),
    )
    cc.add_group(
        subparsers,
        "backup",
        "full-database backup and restore",
        cc.Command(
            "create",
            "create a backup file plus .meta.json sidecar (0600)",
            backup.create_backup,
            args=(
                cc.arg("output"),
                cc.arg("--force", action="store_true", help="overwrite an existing backup"),
            ),
            kind="data",
            permission="backup",
        ),
        cc.Command(
            "list",
            "list backups in a directory by their sidecars",
            backup.list_backups,
            args=(cc.arg("directory"),),
            fields={"directory": "directory"},
            mutating=False,
            kind="rows",
            raw_result=True,
            permission="read",
        ),
        cc.Command(
            "info",
            "show backup metadata and verify size/checksum",
            backup.backup_info,
            args=(cc.arg("path"),),
            fields={"path": "path"},
            mutating=False,
            kind="data",
            raw_result=True,
            permission="read",
        ),
        cc.Command(
            "restore",
            "restore a backup (checksum-verified, atomic rename)",
            backup.restore_backup,
            args=(
                cc.arg("backup"),
                cc.arg("--target", default=None, help="target database (default: --db path)"),
                cc.arg("--force", action="store_true"),
                cc.arg("--yes", action="store_true", help="confirm overwriting the target"),
            ),
            kind="data",
            permission="backup",
        ),
    )
