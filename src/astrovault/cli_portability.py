"""CLI surface for import/export and backup/restore (declarations only).

Export and backup creation require an actor and are audited even though
they do not change registry data: they copy the whole record out, and the
audit trail should say who did that and when.
"""

from __future__ import annotations

from typing import Any

from astrovault import backup
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault.portability_export import export_data
from astrovault.portability_import import import_data
from astrovault.portability_specs import ENTITY_MAP

_ENTITIES_HELP = f"entities: {', '.join(ENTITY_MAP)}"


def _top(subparsers: Any, name: str, help_text: str, func: Any, args: tuple[ca.Arg, ...]) -> None:
    """A top-level import/export command: data payload, import permission."""
    cg.add_command(
        subparsers,
        cmd.mutate(name, help_text, func, args, kind="data", raw_result=True, permission="import"),
    )


def register_portability(subparsers: Any) -> None:
    _top(
        subparsers,
        "export",
        "export a JSON bundle (or one entity as CSV) to a file or stdout",
        export_data,
        (
            ca.arg("--format", default="json", choices=("json", "csv"), dest="output_format"),
            ca.arg("--entities", default=None, help=f"comma-separated filter; {_ENTITIES_HELP}"),
            ca.arg("--entity", default=None, help="single entity for CSV export"),
            ca.arg("--output", default=None, help="output file (default: stdout)"),
        ),
    )
    _top(
        subparsers,
        "import",
        "import a JSON bundle or per-entity CSV (all-or-nothing by default)",
        import_data,
        (
            ca.arg("path", help="input file, or - for stdin"),
            ca.arg("--format", default="json", choices=("json", "csv"), dest="input_format"),
            ca.arg("--entity", default=None, help="entity for CSV import"),
            ca.arg("--skip-invalid", action="store_true", dest="skip_invalid"),
            ca.arg("--update-existing", action="store_true", dest="update_existing"),
            ca.arg("--dry-run", action="store_true", dest="dry_run"),
        ),
    )
    cg.backup_group(
        subparsers,
        "backup",
        "full-database backup and restore",
        cmd.mutate(
            "create",
            "create a backup file plus .meta.json sidecar (0600)",
            backup.create_backup,
            (
                ca.arg("output"),
                ca.arg("--force", action="store_true", help="overwrite an existing backup"),
            ),
            kind="data",
        ),
        cmd.rows_command(
            "list",
            "list backups in a directory by their sidecars",
            backup.list_backups,
            (ca.arg("directory"),),
            raw_result=True,
        ),
        cmd.read_command(
            "info",
            "show backup metadata and verify size/checksum",
            backup.backup_info,
            (ca.arg("path"),),
            kind="data",
            raw_result=True,
        ),
        cmd.mutate(
            "restore",
            "restore a backup (checksum-verified, atomic rename)",
            backup.restore_backup,
            (
                ca.arg("backup"),
                ca.arg("--target", default=None, help="target database (default: --db path)"),
                ca.arg("--force", action="store_true"),
                ca.arg("--yes", action="store_true", help="confirm overwriting the target"),
            ),
            kind="data",
        ),
    )
