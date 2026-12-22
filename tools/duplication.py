#!/usr/bin/env python3
"""Measure code duplication and gate it in CI.

Reports, over non-blank non-comment Python lines:
- exact duplicate-line percentage (raw, and filtered of trivial lines),
- repeated 6-line blocks (import lines excluded: a shared import
  header is a declaration every module makes, not copied logic --
  the same reason the filtered measure ignores imports),
Ceilings are arguments with defaults ratcheted to the measured level;
lower them as duplication falls, never raise them to pass.
"""

from __future__ import annotations

import argparse
import collections
import pathlib
import sys

TRIVIAL = {"pass", "return", "else:", "try:", ")", "]", "}", "break", "continue"}


def is_substantive(text: str) -> bool:
    """Filtered measure: ignore imports, punctuation, and very short lines.

    Idiomatic Python repeats short structural lines (closing brackets,
    ``with store.transaction():``) in every module; the filtered measure
    counts only lines long enough to carry duplicated logic.
    """
    if text in TRIVIAL or len(text) < 12:
        return False
    if text.startswith(("import ", "from ")):
        return False
    return any(char.isalpha() for char in text)


def collect_lines(roots: list[pathlib.Path]) -> list[tuple[pathlib.Path, int, str]]:
    lines: list[tuple[pathlib.Path, int, str]] = []
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                text = raw.strip()
                if text and not text.startswith("#"):
                    lines.append((path, number, text))
    return lines


def duplicate_percent(texts: list[str]) -> float:
    if not texts:
        return 0.0
    counts = collections.Counter(texts)
    duplicated = sum(count - 1 for count in counts.values() if count > 1)
    return 100.0 * duplicated / len(texts)


def repeated_blocks(lines: list[tuple[pathlib.Path, int, str]], size: int = 6) -> int:
    blocks: collections.Counter[tuple[str, ...]] = collections.Counter()
    by_file: dict[pathlib.Path, list[str]] = collections.defaultdict(list)
    for path, _number, text in lines:
        if text.startswith(("import ", "from ")):
            continue
        by_file[path].append(text)
    for texts in by_file.values():
        for index in range(len(texts) - size + 1):
            blocks[tuple(texts[index : index + size])] += 1
    return sum(1 for count in blocks.values() if count > 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", nargs="+", type=pathlib.Path)
    parser.add_argument("--max-duplicate-percent", type=float, default=33.98)
    parser.add_argument("--max-filtered-percent", type=float, default=20.10)
    parser.add_argument("--max-repeated-blocks", type=int, default=0)
    args = parser.parse_args(argv)

    lines = collect_lines(args.roots)
    texts = [text for _path, _number, text in lines]
    filtered = [text for text in texts if is_substantive(text)]
    raw_percent = duplicate_percent(texts)
    filtered_percent = duplicate_percent(filtered)
    blocks = repeated_blocks(lines)
    print(f"lines measured: {len(texts)}")
    print(f"duplicate lines raw: {raw_percent:.2f}% (ceiling {args.max_duplicate_percent}%)")
    print(
        f"duplicate lines filtered: {filtered_percent:.2f}% "
        f"(ceiling {args.max_filtered_percent}%)"
    )
    print(f"repeated 6-line blocks: {blocks} (ceiling {args.max_repeated_blocks})")
    failed = (
        raw_percent > args.max_duplicate_percent
        or filtered_percent > args.max_filtered_percent
        or blocks > args.max_repeated_blocks
    )
    if failed:
        print("duplication gate FAILED", file=sys.stderr)
        return 1
    print("duplication gate passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
