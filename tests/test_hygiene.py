import subprocess
from pathlib import Path

from astrovault.metrics import ENTITIES
from astrovault.registry_common import _ID_TABLES
from astrovault.schema import CODE_TABLES
from astrovault.sql_literals import (
    EXISTS_BY_CODE_SQL,
    FETCH_BY_CODE_SQL,
    FETCH_BY_ID_SQL,
    STATUS_COUNTS_SQL,
)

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
        if "TODO" in path.read_text() or "FIXME" in path.read_text()
    ]
    assert offenders == []


def _s608_sites() -> list[tuple[Path, int, str]]:
    root = Path(__file__).resolve().parent.parent
    marker = "# noqa: " + "S608"
    sites = []
    for base in (root / "src", root / "tests"):
        for path in sorted(base.rglob("*.py")):
            for number, line in enumerate(path.read_text().splitlines(), start=1):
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
    assert set(STATUS_COUNTS_SQL) == {label for label, _table, _health in ENTITIES}


def test_literal_sql_mappings_name_their_table() -> None:
    for mapping in (FETCH_BY_CODE_SQL, EXISTS_BY_CODE_SQL, FETCH_BY_ID_SQL):
        for table, sql in mapping.items():
            assert f"FROM {table} " in sql, (table, sql)
    tables = {label: table for label, table, _health in ENTITIES}
    for label, sql in STATUS_COUNTS_SQL.items():
        assert f"FROM {tables[label]} " in sql, (label, sql)
