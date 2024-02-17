"""Export: versioned JSON bundles and per-entity CSV.

A bundle is a JSON object with a ``format``/``format_version`` envelope,
``exported_at``, the source ``schema_version``, per-entity ``counts``, and
``entities`` sections in dependency order, rows ordered by code. Export is
deterministic for a given database state apart from ``exported_at``.

CSV is one entity per file/stdout. Text cells that a spreadsheet would read
as a formula (leading ``=``, ``+``, ``-``, or ``@``, optionally after
whitespace) are prefixed with a single quote; a cell already starting with
a quote before such a character gains one more, so import can strip exactly
one and round-trip losslessly. This is the documented formula-injection
guard; other CSV readers see the quote as data.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path as _Path

from astrovault import validation as v
from astrovault.errors import EnvironmentProblemError, ValidationError
from astrovault.portability_specs import ENTITIES, ENTITY_MAP, EntitySpec
from astrovault.store import Row, Store

BUNDLE_FORMAT = "astrovault-bundle"
BUNDLE_FORMAT_VERSION = 1
_FORMULA_LEAD = ("=", "+", "-", "@")


def select_entities(names: str | None) -> tuple[EntitySpec, ...]:
    """Resolve a comma-separated entity filter, in dependency order."""
    if not names:
        return ENTITIES
    wanted = [part.strip() for part in names.split(",") if part.strip()]
    unknown = [name for name in wanted if name not in ENTITY_MAP]
    if unknown or not wanted:
        raise ValidationError(
            f"unknown entit{'y' if len(unknown) == 1 else 'ies'}: {', '.join(unknown)}; "
            f"known: {', '.join(ENTITY_MAP)}",
            code="unknown_entity",
        )
    return tuple(spec for spec in ENTITIES if spec.name in wanted)


def entity_rows(store: Store, spec: EntitySpec) -> list[Row]:
    columns = ", ".join(spec.columns)
    return store.query(f"SELECT {columns} FROM {spec.table} ORDER BY code")  # noqa: S608


def build_bundle(store: Store, specs: tuple[EntitySpec, ...]) -> dict[str, object]:
    entities = {spec.name: entity_rows(store, spec) for spec in specs}
    return {
        "format": BUNDLE_FORMAT,
        "format_version": BUNDLE_FORMAT_VERSION,
        "exported_at": v.format_datetime(v.utc_now()),
        "schema_version": store.schema_version(),
        "counts": {name: len(rows) for name, rows in entities.items()},
        "entities": entities,
    }


def guard_cell(text: str) -> str:
    """Prefix spreadsheet-formula-looking text with a single quote."""
    stripped = text.lstrip(" \t\r\n")
    if stripped[:1] in _FORMULA_LEAD:
        return "'" + text
    if stripped[:1] == "'" and stripped[1:2] in _FORMULA_LEAD:
        return "'" + text
    return text


def unguard_cell(text: str) -> str:
    """Strip exactly the quote :func:`guard_cell` added, if present."""
    if text[:1] == "'":
        rest = text[1:].lstrip(" \t\r\n")
        if rest[:1] in _FORMULA_LEAD or (rest[:1] == "'" and rest[1:2] in _FORMULA_LEAD):
            return text[1:]
    return text


def render_csv(spec: EntitySpec, rows: list[Row]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(spec.columns)
    for row in rows:
        writer.writerow(
            [
                ""
                if row[name] is None
                else guard_cell(row[name])
                if isinstance(row[name], str)
                else str(row[name])
                for name in spec.columns
            ]
        )
    return buffer.getvalue()


def export_data(
    store: Store,
    *,
    actor: str,
    output_format: str = "json",
    entities: str | None = None,
    entity: str | None = None,
    output: str | None = None,
) -> tuple[object, str]:
    """Export and audit; return ``(payload, kind)`` for the CLI renderer.

    With ``output`` the payload is a summary row (counts, path); without it
    the bundle/CSV text itself is the payload (kind ``text``) for stdout.
    """
    actor = v.require_actor(actor)
    if output_format not in ("json", "csv"):
        raise ValidationError(
            f"format must be json or csv: {output_format!r}", code="invalid_format"
        )
    if output_format == "csv":
        if entities:
            raise ValidationError(
                "CSV export takes one --entity, not --entities", code="csv_single_entity"
            )
        if not entity:
            raise ValidationError("CSV export requires --entity", code="entity_required")
        specs = select_entities(entity)
        if len(specs) != 1:
            raise ValidationError("CSV export takes exactly one entity", code="csv_single_entity")
    else:
        if entity:
            raise ValidationError(
                "JSON export takes --entities, not --entity", code="json_entities_filter"
            )
        specs = select_entities(entities)
    if output_format == "json":
        bundle = build_bundle(store, specs)
        text = json.dumps(bundle, indent=2, sort_keys=False) + "\n"
        counts = bundle["counts"]
    else:
        rows = entity_rows(store, specs[0])
        text = render_csv(specs[0], rows)
        counts = {specs[0].name: len(rows)}
    if output is not None:
        path = _Path(output)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        except OSError as exc:
            raise EnvironmentProblemError(
                f"cannot write export to {path}: {exc}", code="export_unwritable"
            ) from exc
    with store.transaction():
        store.audit(
            actor,
            "export.create",
            "export",
            output_format,
            {"entities": [spec.name for spec in specs], "counts": counts, "output": output},
        )
    if output is None:
        return text, "text"
    return {"format": output_format, "output": output, "counts": counts}, "data"
