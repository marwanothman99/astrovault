"""Documentation guards: the reference and catalogue cannot drift.

The command reference is generated from the parser; these tests
regenerate it, parse the committed file back against the parser
(every leaf command documented, every documented flag real), and
compare the report catalogue's declared filters with the actual
``report`` subcommand flags.
"""

import argparse
import importlib.util
import re
from pathlib import Path
from types import ModuleType

from astrovault.cli import build_parser
from astrovault.vocab_operations import REPORT_CATALOGUE

ROOT = Path(__file__).resolve().parent.parent


def _load_generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "command_reference", ROOT / "tools" / "command_reference.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _leaves(
    parser: argparse.ArgumentParser, path: tuple[str, ...] = ()
) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            leaves: dict[str, argparse.ArgumentParser] = {}
            for name, sub in action.choices.items():
                leaves.update(_leaves(sub, (*path, name)))
            return leaves
    return {" ".join(path): parser}


def _flags(parser: argparse.ArgumentParser) -> set[str]:
    return {
        flag
        for action in parser._actions
        for flag in action.option_strings
        if flag not in ("-h", "--help")
    }


def test_command_reference_is_generated_and_current() -> None:
    generator = _load_generator()
    committed = (ROOT / "docs" / "command-reference.md").read_text(encoding="utf-8")
    assert committed == generator.generate()
    for command in generator.PARTIAL_EXIT:
        assert command in _leaves(build_parser())


def test_every_leaf_command_documented_with_real_flags() -> None:
    reference = (ROOT / "docs" / "command-reference.md").read_text(encoding="utf-8")
    rows = dict(re.findall(r"^\| `astrovault ([^`]+)` \| (.*) \|", reference, flags=re.MULTILINE))
    leaves = _leaves(build_parser())
    assert set(rows) == set(leaves)
    all_flags = set().union(*(_flags(leaf) for leaf in leaves.values()))
    all_flags |= _flags(build_parser())
    for command, leaf in leaves.items():
        documented = set(re.findall(r"--[a-z][a-z0-9-]*", rows[command]))
        assert _flags(leaf) <= documented, command
        assert documented <= all_flags, command


def test_report_catalogue_filters_match_parser() -> None:
    leaves = _leaves(build_parser())
    for name, _summary, filters in REPORT_CATALOGUE:
        assert _flags(leaves[f"report {name}"]) == set(filters), name


def test_readme_quick_start_executes(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The marked README quick-start block runs clean on a fresh database.

    ``uv sync`` is skipped (the test environment is the sync) and
    ``uv run astrovault`` becomes the in-process CLI; exports set the
    environment exactly as a reader's shell would. Every command must
    exit 0 — partial-answer examples belong in prose, not the
    quick start.
    """
    import shlex

    from astrovault.cli import main

    readme = (ROOT / "README.md").read_text()
    marker = "<!-- astrovault:exec quick-start -->"
    assert marker in readme
    block = readme.split(marker, 1)[1].split("```bash", 1)[1].split("```", 1)[0]
    logical: list[str] = []
    for line in block.splitlines():
        line = line.rstrip()
        if logical and logical[-1].endswith("\\"):
            logical[-1] = logical[-1][:-1] + line.strip()
        elif line.strip():
            logical.append(line.strip())
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ASTROVAULT_DB", str(tmp_path / "observatory.db"))
    executed = 0
    for command in logical:
        if command.startswith("uv sync"):
            continue
        if command.startswith("export "):
            name, _, value = command[len("export ") :].partition("=")
            if name != "ASTROVAULT_DB":  # keep the database inside tmp_path
                monkeypatch.setenv(name, value)
            continue
        assert command.startswith("uv run astrovault"), command
        argv = shlex.split(command[len("uv run astrovault") :])
        assert main(argv) == 0, command
        executed += 1
    assert executed >= 40
