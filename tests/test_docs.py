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
from astrovault.declarations import REPORT_CATALOGUE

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
    committed = (ROOT / "docs" / "command-reference.md").read_text()
    assert committed == generator.generate()
    for command in generator.PARTIAL_EXIT:
        assert command in _leaves(build_parser())


def test_every_leaf_command_documented_with_real_flags() -> None:
    reference = (ROOT / "docs" / "command-reference.md").read_text()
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
