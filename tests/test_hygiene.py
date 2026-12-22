import subprocess
from pathlib import Path

from astrovault.entity_registry import COUNT_SQL, STATUS_SQL
from astrovault.registry_tables import _ID_TABLES
from astrovault.schema import CODE_TABLES
from astrovault.sql_literals import EXISTS_BY_CODE_SQL, FETCH_BY_CODE_SQL, FETCH_BY_ID_SQL

# Ratchet: v0.21 literalised the fragment-built queries down from 103
# S608 suppressions to the seven allowlist-guarded generic helpers.
# Lower this ceiling as sites are literalised; never raise it.
S608_CEILING = 7

FORBIDDEN_NAMES = {"STATE.md", "TODO.md", "PLAN.md", "NOTES.md", "SCRATCH.md"}
FORBIDDEN_SUFFIXES = (".db", ".sqlite3", ".log", ".pyc")


def tracked_files() -> list[str]:
    root = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    )
    return result.stdout.splitlines()


def test_no_internal_notes_or_artifacts_tracked() -> None:
    offenders = []
    for name in tracked_files():
        base = Path(name).name
        if (
            base in FORBIDDEN_NAMES
            or base == ".env"
            or (base.startswith(".env.") and base != ".env.example")
            or name.endswith(FORBIDDEN_SUFFIXES)
            or "__pycache__" in name
            or name.startswith(".venv/")
        ):
            offenders.append(name)
    assert offenders == []


def test_no_todo_markers_in_source() -> None:
    root = Path(__file__).resolve().parent.parent / "src"
    offenders = [
        str(path.relative_to(root))
        for path in root.rglob("*.py")
        if "TODO" in path.read_text(encoding="utf-8") or "FIXME" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def _s608_sites() -> list[tuple[Path, int, str]]:
    root = Path(__file__).resolve().parent.parent
    marker = "# noqa: " + "S608"
    sites = []
    for base in (root / "src", root / "tests"):
        for path in sorted(base.rglob("*.py")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if marker in line:
                    sites.append((path.relative_to(root), number, line.strip()))
    return sites


def test_s608_suppressions_stay_at_or_below_ceiling() -> None:
    sites = _s608_sites()
    assert len(sites) <= S608_CEILING, sites


def test_every_s608_suppression_names_its_allowlist() -> None:
    marker = "# noqa: " + "S608"
    unjustified = []
    for path, number, line in _s608_sites():
        justification = line.split(marker, 1)[1].strip()
        if not justification.startswith("- ") or len(justification) < 12:
            unjustified.append(f"{path}:{number}: {line}")
    assert unjustified == []


def test_literal_sql_mappings_cover_their_allowlists() -> None:
    assert set(FETCH_BY_CODE_SQL) == set(CODE_TABLES)
    assert set(EXISTS_BY_CODE_SQL) == set(CODE_TABLES)
    assert set(FETCH_BY_ID_SQL) == set(_ID_TABLES)


def test_literal_sql_mappings_name_their_table() -> None:
    for mapping in (FETCH_BY_CODE_SQL, EXISTS_BY_CODE_SQL, FETCH_BY_ID_SQL):
        for table, sql in mapping.items():
            assert f"FROM {table} " in sql, (table, sql)
    for label, sql in COUNT_SQL.items():
        assert sql.startswith("SELECT COUNT(*) AS n FROM "), (label, sql)
    for label, sql in STATUS_SQL.items():
        assert sql.startswith("SELECT status, COUNT(*) AS n FROM "), (label, sql)
        assert sql.endswith(" GROUP BY status"), (label, sql)


# Module-size ratchet (v0.25): no src module over 400 lines. The four
# modules split this round stay at or under ~300. Schema migration
# data modules are exempt by name: they are append-only DDL records
# whose size is history, not logic, and splitting one would rewrite
# released migration text. Pre-existing modules over the ceiling are
# capped at their v0.25 size and may only shrink; when one drops to
# 400 or below its entry must be deleted, never raised.
MODULE_LINE_CEILING = 400
SPLIT_MODULE_CEILING = 300
SPLIT_MODULES = ("metrics.py", "cli_spectroscopy.py")
MIGRATION_DATA_MODULES = frozenset(
    {
        "schema_migrations_astrometry.py",
        "schema_migrations_astronomy.py",
        "schema_migrations_commerce.py",
        "schema_migrations_data.py",
        "schema_migrations_engineering.py",
        "schema_migrations_exoplanets.py",
        "schema_migrations_facilities.py",
        "schema_migrations_grants.py",
        "schema_migrations_observability.py",
        "schema_migrations_operations.py",
        "schema_migrations_optics.py",
        "schema_migrations_photometry.py",
        "schema_migrations_pipeline.py",
        "schema_migrations_portability.py",
        "schema_migrations_preservation.py",
        "schema_migrations_publications.py",
        "schema_migrations_releases.py",
        "schema_migrations_safety.py",
        "schema_migrations_spectroscopy.py",
        "schema_migrations_staff.py",
        "schema_migrations_surveys.py",
        "schema_migrations_tac.py",
        "schema_migrations_vo.py",
        "schema_migrations_minor_planets.py",
        "schema_migrations_microlensing.py",
        "schema_migrations_radio.py",
        "schema_migrations_ao.py",
        "schema_migrations_gw.py",
    }
)
# Empty since v0.27: every legacy module shrank under the ceiling.
LEGACY_MODULE_CAPS: dict[str, int] = {}


def _module_lines() -> dict[str, int]:
    root = Path(__file__).resolve().parent.parent / "src" / "astrovault"
    return {
        path.name: len(path.read_text(encoding="utf-8").splitlines()) for path in root.glob("*.py")
    }


def test_no_src_module_over_line_ceiling() -> None:
    sizes = _module_lines()
    offenders = {
        name: lines
        for name, lines in sizes.items()
        if lines > MODULE_LINE_CEILING and name not in MIGRATION_DATA_MODULES
    }
    assert set(offenders) == set(LEGACY_MODULE_CAPS), offenders
    for name, cap in LEGACY_MODULE_CAPS.items():
        assert sizes[name] <= cap, (name, sizes[name], cap)
        assert sizes[name] > MODULE_LINE_CEILING, f"{name} shrank; delete its legacy cap"


def test_split_modules_stay_small() -> None:
    sizes = _module_lines()
    for name in SPLIT_MODULES:
        assert sizes[name] <= SPLIT_MODULE_CEILING, (name, sizes[name])


def test_migration_exemptions_name_real_modules() -> None:
    sizes = _module_lines()
    assert set(sizes) >= MIGRATION_DATA_MODULES
    declared = {name for name in sizes if name.startswith("schema_migrations_")}
    assert declared == MIGRATION_DATA_MODULES, declared ^ MIGRATION_DATA_MODULES
