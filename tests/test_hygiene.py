import subprocess
from pathlib import Path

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
