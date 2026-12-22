#!/usr/bin/env python3
"""Generate docs/command-reference.md from the CLI parser.

The reference is generated, never hand-edited: every leaf command, its
help text, positionals, and flags come from ``build_parser()``, so the
documentation cannot drift from the surface. A guard test regenerates
the document in memory and compares it with the committed file, and
independently parses the committed reference back against the parser.

Usage: python tools/command_reference.py [--check]
"""

from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))

from astrovault.cli import build_parser

HEADER = """# Command reference

Generated from the CLI parser by `tools/command_reference.py`; do not
edit by hand. Regenerate after changing any command declaration:

```bash
python tools/command_reference.py
```

Global flags come before the command group. Exit codes: 0 answered,
1 negative or partial answer, 2 unusable input or environment.
Mutations require an actor (`--actor` or `ASTROVAULT_ACTOR`); reads do not.
"""

# Partial-answer commands: the report prints in full and the exit code is
# 1 while the named condition stands. Declared here because argparse
# cannot express it; the guard test checks each name is a real command.
PARTIAL_EXIT = {
    "calibration-plan coverage": "exits 1 while any plan is in deficit",
    "product access": "exits 1 while the product is embargoed",
    "archive verify": "exits 1 on any reconciliation problem",
    "maintenance create": "exits 1 when booked runs are affected",
    "maintenance due": "exits 1 while anything is overdue",
    "conditions evaluate": "exits 1 unless conditions are safe",
    "credits verify": "exits 1 on any balance mismatch",
    "invoice overdue": "exits 1 while anything is overdue",
    "invoice verify": "exits 1 on any reconciliation problem",
    "health": "exits 1 when a database check fails (degraded)",
    "import": "exits 1 when any row fails or a status downgrades",
    "backup info": "exits 1 when verification fails",
    "run check-visibility": "exits 1 while any planned target violates constraints",
    "schedule suggest": "exits 1 while any candidate is unscheduled",
    "shift coverage": "exits 1 while any shift kind is understaffed",
    "shift check": "exits 1 when the proposed shift would be refused",
    "staff expiring": "exits 1 while any certification is expired",
    "shift coverage-range": "exits 1 while any date in the range is understaffed",
    "handover digest": "exits 1 while any critical item is unacknowledged",
    "shift available": "exits 1 when nobody can take the proposed shift",
    "site brief": "exits 1 while the site needs attention",
    "shift plan": "exits 1 while any date cannot be fully staffed",
    "shift apply-plan": "exits 1 while any proposal is refused or unfilled",
    "oncall at": "exits 1 when nobody is on call",
    "oncall next": "exits 1 when no on-call shift is rostered",
    "oncall gaps": "exits 1 while any coverage gap stands",
    "config check": "exits 1 while the config is incompatible with the run",
    "job claim-next": "exits 1 when no unblocked job is queued",
    "job graph": "exits 1 when the graph is truncated",
    "job stale": "exits 1 while any running job has gone quiet",
    "assignment auto-assign": "exits 1 while any proposal cannot reach its target",
    "telemetry ingest": "exits 1 when any row fails",
    "telemetry stale": "exits 1 while any channel is stale",
    "pointing report": "exits 1 unless the model RMS is accepted",
    "detector evaluate": "exits 1 unless acceptance criteria pass",
    "survey generate-visits": "exits 1 when any slot conflicts",
    "survey compliance": "exits 1 while the program is non-compliant",
    "followup report": "exits 1 while expired requests pend",
    "grant burn-rate": "exits 1 while any category is at over-budget risk",
    "agreement compliance": "exits 1 while guaranteed minutes fall short",
    "milestone overdue": "exits 1 while any milestone is overdue",
    "expenditure pending": "exits 1 while recorded expenditures are stale",
    "grant forecast": "exits 1 when a category forecasts an overrun",
    "agreement expiring": "exits 1 while an active agreement ends in the window",
    "release publish": "exits 1 listing embargoed items, publishing nothing",
    "release verify": "exits 1 when the manifest does not match or was never published",
    "classification import": "exits 1 when any row fails",
    "preservation compliance": "exits 1 while any assigned product is non-compliant",
    "preservation refresh-due": "exits 1 while a due location holds copies",
    "fixity audit": "exits 1 on any mismatch or missing copy",
    "media-migration execute": "exits 1 when execution fails part-way (resumable)",
    "power load": "exits 1 while any power system is overloaded",
    "cooling deviation": "exits 1 while any reading in range is out of band",
    "network sla": "exits 1 while any link is below its SLA target or unchecked",
    "facility readiness": "exits 1 while the site is not ready",
    "facility report": "exits 1 while any site is not ready",
    "mirror train": "exits 1 while the optic train is weak",
    "mirror recoat-due": "exits 1 while any mirror is due for recoating",
    "iq summary": "exits 1 while the night is empty or over the seeing ceiling",
    "iq nights": "exits 1 while the range holds no readings",
    "throughput trend": "exits 1 while any decline exceeds tolerance",
    "publication acknowledgement": "exits 1 while proposal/grant/facility links are missing",
    "publication unpublished": "exits 1 while old allocations lack an impact publication",
    "bibliography import": "exits 1 when any entry fails",
    "vo query": "exits 1 when the result is truncated at the row cap",
    "vo run-saved": "exits 1 when the result is truncated at the row cap",
    "transit predict": "exits 1 when the page does not reach the last cycle",
    "transit observable": "exits 1 when the scan cap truncates the range",
    "candidate priority": "exits 1 while a candidate lacks a window or depth SNR",
    "wavesol drift": "exits 1 while the shift exceeds tolerance",
    "feature redshift": "exits 1 while any feature is a redshift outlier",
    "feature identify": "exits 1 when the candidate list is truncated",
    "photometry ingest": "exits 1 when any row fails",
    "photometry calibrate": "exits 1 when no comparison star was measured that night",
    "standard-star zero-point": "exits 1 when no active standard was measured that night",
    "position pm-fit": "exits 1 while proper-motion outliers stand",
    "position parallax-fit": "exits 1 while outliers stand or parallax is non-positive",
    "crossmatch targets": "exits 1 while ambiguous counterparts stand",
    "crossmatch nearest": "exits 1 when no counterpart lies inside the radius",
    "minor-planet position": "exits 1 for a lost object",
    "minor-planet ephemeris": "exits 1 for a lost object or no observable row",
    "occultation chord-fit": "exits 1 while no circle can be stated or negatives conflict",
    "alert ingest": "exits 1 when any row fails",
    "alert triage": "exits 1 when the packet is rejected by stream rules",
    "microlensing predict": "exits 1 for a false-alarm event",
    "microlensing threshold": "exits 1 when the threshold is never or always crossed",
    "microlensing residuals": "exits 1 while anomalous points stand or none are usable",
    "microlensing refit": "exits 1 when the refit cannot run",
    "array uv-coverage": "exits 1 without two operational antennas or a nonzero uv radius",
    "radio rfi-check": "exits 1 while any observation overlaps RFI",
    "ao budget-compare": "exits 1 while measured residual is over budget or unmeasured",
    "laser check": "exits 1 while any propagation safety blocker stands",
    "gw campaign-coverage": "exits 1 while covered probability is below the campaign target",
    "skymap coverage": "exits 1 while the 90 percent credible region cannot be stated",
    "skymap plan": "exits 1 while covered probability is below the plan target",
    "counterpart vet": "exits 1 while the candidate is rejected or scores below 500",
}


def _subparsers(parser: argparse.ArgumentParser) -> argparse._SubParsersAction | None:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action
    return None


def _help_texts(parser: argparse.ArgumentParser) -> dict[str, str]:
    action = _subparsers(parser)
    if action is None:
        return {}
    return {choice.dest: (choice.help or "") for choice in action._choices_actions}


def _leaves(
    parser: argparse.ArgumentParser, path: tuple[str, ...] = ()
) -> list[tuple[tuple[str, ...], argparse.ArgumentParser, str]]:
    action = _subparsers(parser)
    if action is None:
        return [(path, parser, "")]
    helps = _help_texts(parser)
    leaves: list[tuple[tuple[str, ...], argparse.ArgumentParser, str]] = []
    for name, sub in action.choices.items():
        for leaf_path, leaf, _ in _leaves(sub, (*path, name)):
            leaves.append(
                (leaf_path, leaf, helps.get(name, "") if len(leaf_path) == len(path) + 1 else _)
            )
    return leaves


def _describe(action: argparse.Action) -> str:
    if action.option_strings:
        label = ", ".join(f"`{flag}`" for flag in action.option_strings)
        if action.metavar:
            label += f" {action.metavar}"
        elif action.nargs != 0 and action.const is None:
            label += f" {action.dest.upper()}"
    else:
        label = f"`{action.dest}`"
    notes = []
    if action.required:
        notes.append("required")
    if action.choices:
        notes.append("one of: " + ", ".join(f"`{choice}`" for choice in action.choices))
    if action.default not in (None, False, "", argparse.SUPPRESS):
        notes.append(f"default `{action.default}`")
    if action.help:
        notes.append(action.help)
    return label + (" — " + "; ".join(notes) if notes else "")


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def generate() -> str:
    parser = build_parser()
    lines = [HEADER, "## Global flags", ""]
    for action in parser._actions:
        if action.option_strings and "-h" not in action.option_strings:
            lines.append(f"- {_describe(action)}")
    lines.append("")
    current_group: str | None = None
    for path, leaf, help_text in _leaves(parser):
        group = path[0] if len(path) > 1 else "top level"
        if group != current_group:
            lines.extend(
                [f"## {group}", "", "| Command | Arguments | Description |", "| --- | --- | --- |"]
            )
            current_group = group
        command = " ".join(path)
        arguments = [
            _describe(action) for action in leaf._actions if "-h" not in action.option_strings
        ]
        description = help_text[0].upper() + help_text[1:] + "." if help_text else ""
        if command in PARTIAL_EXIT:
            description += f" Partial answer: {PARTIAL_EXIT[command]}."
        lines.append(
            f"| `astrovault {command}` | {_cell('; '.join(arguments) or '—')} "
            f"| {_cell(description)} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    target = pathlib.Path(__file__).resolve().parent.parent / "docs" / "command-reference.md"
    rendered = generate()
    if "--check" in args:
        if target.read_text(encoding="utf-8") != rendered:
            print(f"{target} is stale; regenerate it", file=sys.stderr)
            return 1
        print(f"{target} is current")
        return 0
    target.write_text(rendered, encoding="utf-8")
    print(f"wrote {target} ({len(rendered.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
