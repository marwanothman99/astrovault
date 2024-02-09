"""Import: JSON bundles and per-entity CSV into the registries.

Semantics, honestly stated:

- One transaction for the whole file, one savepoint per row. By default any
  row failure rolls the whole file back (exit 1, full row report).
  ``--skip-invalid`` commits the valid rows and reports the skipped ones
  (exit 1, partial). ``--dry-run`` validates and reports would-apply
  counts, then rolls back either way.
- New rows go through the domain creators, so every cross-entity rule and
  audit entry a hand-created record gets applies to imports too.
  ``--update-existing`` writes mutable fields through the validated,
  audited update path; without it a duplicate code is a row failure.
- Statuses replay after creation, roughly in reverse dependency order,
  through the declared transitions. States that encode other records
  cannot be replayed from a bundle: a proposal decided in review (needs
  reviews) imports as ``submitted`` and a ``full`` program (needs bookings)
  as ``open``, each with a warning and a partial exit. Backup/restore is
  the full-fidelity path.
- Envelope problems (bad format, format_version mismatch, unknown entity,
  malformed JSON/CSV structure) are exit 2 before any row is attempted.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.errors import EnvironmentProblemError, AstrovaultError, ValidationError
from astrovault.portability_export import (
    BUNDLE_FORMAT,
    BUNDLE_FORMAT_VERSION,
    select_entities,
    unguard_cell,
)
from astrovault.portability_rows import check_references, coerce_csv, validate_row
from astrovault.portability_specs import ENTITIES, ENTITY_MAP, EntitySpec
from astrovault.portability_status import apply_status, open_cycles_for_submission
from astrovault.schema import LATEST_VERSION
from astrovault.store import Row, Store

# Status replay order: children and lifecycle-heavy entities first, the
# registries other rows depend on (institution, site) last.
STATUS_ORDER = (
    "proposals",
    "cycles",
    "calibration_plans",
    "archive_locations",
    "targets",
    "visitor_programs",
    "instruments",
    "telescopes",
    "investigators",
    "institutions",
    "sites",
    "actors",
)


class _Rollback(Exception):
    """Internal: unwind the import transaction carrying the report."""

    def __init__(self, report: dict[str, object]) -> None:
        self.report = report


def read_input(path: str) -> str:
    if path == "-":
        import sys

        return sys.stdin.read()
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise EnvironmentProblemError(
            f"cannot read import file {path}: {exc}", code="import_unreadable"
        ) from exc
    except UnicodeDecodeError as exc:
        raise ValidationError(
            f"import file is not UTF-8 text: {path}", code="import_not_text"
        ) from exc


def parse_bundle(text: str) -> dict[str, list[object]]:
    try:
        bundle = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"malformed JSON bundle: {exc}", code="malformed_json") from exc
    if not isinstance(bundle, dict):
        raise ValidationError("bundle must be a JSON object", code="bundle_not_object")
    if bundle.get("format") != BUNDLE_FORMAT:
        raise ValidationError(
            f"not a {BUNDLE_FORMAT} bundle: format={bundle.get('format')!r}",
            code="unknown_bundle_format",
        )
    if bundle.get("format_version") != BUNDLE_FORMAT_VERSION:
        raise ValidationError(
            f"unsupported format_version {bundle.get('format_version')!r}; "
            f"this build reads version {BUNDLE_FORMAT_VERSION}",
            code="format_version_mismatch",
        )
    schema = bundle.get("schema_version")
    if isinstance(schema, int) and schema > LATEST_VERSION:
        raise ValidationError(
            f"bundle schema_version {schema} is newer than this build ({LATEST_VERSION})",
            code="schema_version_too_new",
        )
    entities = bundle.get("entities")
    if not isinstance(entities, dict):
        raise ValidationError("bundle has no entities object", code="bundle_entities_missing")
    unknown = sorted(set(entities) - set(ENTITY_MAP))
    if unknown:
        raise ValidationError(
            f"unknown entit{'y' if len(unknown) == 1 else 'ies'} in bundle: "
            f"{', '.join(unknown)}",
            code="unknown_entity",
        )
    sections: dict[str, list[object]] = {}
    for name, rows in entities.items():
        if not isinstance(rows, list):
            raise ValidationError(f"entities.{name} must be a list", code="bundle_rows_not_list")
        sections[name] = rows
    return sections


def parse_csv(spec: EntitySpec, text: str) -> list[object]:
    try:
        rows = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error as exc:
        raise ValidationError(f"malformed CSV: {exc}", code="malformed_csv") from exc
    if not rows:
        raise ValidationError("CSV file is empty (no header row)", code="csv_empty")
    header = rows[0]
    if header != list(spec.columns):
        raise ValidationError(
            f"CSV header must be exactly: {','.join(spec.columns)}", code="csv_header_mismatch"
        )
    parsed: list[object] = []
    for cells in rows[1:]:
        if not cells:
            continue
        if len(cells) != len(header):
            parsed.append({"__arity__": len(cells)})
            continue
        row: dict[str, object] = {}
        try:
            for field, cell in zip(spec.fields, cells, strict=True):
                row[field.name] = coerce_csv(
                    field,
                    cell if field.kind in ("int", "float", "opt_float") else unguard_cell(cell),
                )
        except ValidationError as error:
            parsed.append({"__error__": (error.code, error.message)})
            continue
        parsed.append(row)
    return parsed


def _update_row(store: Store, actor: str, spec: EntitySpec, values: Row) -> None:
    check_references(store, spec, values)
    mutable = {
        field.name: values[field.name]
        for field in spec.fields
        if field.name not in ("code", "status", "telescope_code")
    }
    with store.transaction():
        rc.update_row(store, spec.table, values["code"], mutable)
        store.audit(
            actor,
            "import.update",
            spec.label,
            str(values["code"]),
            {"entity": spec.name, "fields": sorted(mutable)},
        )


def _create_row(store: Store, actor: str, spec: EntitySpec, values: Row) -> None:
    kwargs = {
        field.creator: values[field.name]
        for field in spec.fields
        if field.creator and field.kind != "status"
    }
    spec.creator(store, actor=actor, **kwargs)


def import_sections(
    store: Store,
    *,
    actor: str,
    sections: dict[str, list[object]],
    source: str,
    skip_invalid: bool = False,
    update_existing: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    actor = v.require_actor(actor)
    failures: list[dict[str, object]] = []
    warnings: list[str] = []
    counts: dict[str, dict[str, int]] = {}
    pending_status: list[tuple[EntitySpec, Row, int]] = []

    def fail(spec: EntitySpec, row_number: int, code: object, error: AstrovaultError) -> None:
        failures.append(
            {
                "entity": spec.name,
                "row": row_number,
                "code": code,
                "error": error.code,
                "message": error.message,
            }
        )
        counts[spec.name]["failed"] += 1

    try:
        with store.transaction():
            for spec in ENTITIES:
                if spec.name not in sections:
                    continue
                counts[spec.name] = {"created": 0, "updated": 0, "failed": 0}
                for index, raw in enumerate(sections[spec.name], start=1):
                    code_hint = raw.get("code") if isinstance(raw, dict) else None
                    try:
                        if isinstance(raw, dict) and "__error__" in raw:
                            code_text, message = raw["__error__"]
                            raise ValidationError(str(message), code=str(code_text))
                        if isinstance(raw, dict) and "__arity__" in raw:
                            raise ValidationError(
                                f"row has {raw['__arity__']} cells, expected {len(spec.columns)}",
                                code="csv_row_arity",
                            )
                        values = validate_row(spec, raw)
                        with store.savepoint():
                            exists = store.exists(spec.table, str(values["code"]))
                            if exists and not update_existing:
                                raise ValidationError(
                                    f"{spec.label} already exists: {values['code']} "
                                    "(use --update-existing to update)",
                                    code="duplicate_code",
                                )
                            if exists:
                                _update_row(store, actor, spec, values)
                                counts[spec.name]["updated"] += 1
                            else:
                                _create_row(store, actor, spec, values)
                                counts[spec.name]["created"] += 1
                        pending_status.append((spec, values, index))
                    except AstrovaultError as error:
                        fail(spec, index, code_hint, error)
            open_cycles_for_submission(
                store, actor, [(spec, values) for spec, values, _i in pending_status]
            )
            by_name = {spec.name: spec for spec in ENTITIES}
            for entity_name in STATUS_ORDER:
                for spec, values, index in pending_status:
                    if spec.name != entity_name:
                        continue
                    try:
                        with store.savepoint():
                            apply_status(store, actor, by_name[entity_name], values, warnings)
                    except AstrovaultError as error:
                        fail(spec, index, values.get("code"), error)
            applied = sum(c["created"] + c["updated"] for c in counts.values())
            report: dict[str, object] = {
                "source": source,
                "dry_run": dry_run,
                "skip_invalid": skip_invalid,
                "update_existing": update_existing,
                "counts": counts,
                "applied": 0 if (dry_run or (failures and not skip_invalid)) else applied,
                "would_apply": applied,
                "failures": failures,
                "warnings": warnings,
            }
            if dry_run or (failures and not skip_invalid):
                raise _Rollback(report)
            store.audit(
                actor,
                "import.summary",
                "import",
                source,
                {"counts": counts, "failures": len(failures), "warnings": warnings},
            )
            return report
    except _Rollback as rollback:
        return rollback.report


def import_data(
    store: Store,
    *,
    actor: str,
    path: str,
    input_format: str = "json",
    entity: str | None = None,
    skip_invalid: bool = False,
    update_existing: bool = False,
    dry_run: bool = False,
) -> tuple[dict[str, object], str, int]:
    if input_format not in ("json", "csv"):
        raise ValidationError(
            f"format must be json or csv: {input_format!r}", code="invalid_format"
        )
    if input_format == "csv" and not entity:
        raise ValidationError("CSV import requires --entity", code="entity_required")
    if input_format == "json" and entity:
        raise ValidationError("JSON import takes a bundle, not --entity", code="json_bundle_only")
    text = read_input(path)
    if input_format == "csv":
        spec = select_entities(entity)[0]
        sections = {spec.name: parse_csv(spec, text)}
    else:
        sections = parse_bundle(text)
    report = import_sections(
        store,
        actor=actor,
        sections=sections,
        source=path,
        skip_invalid=skip_invalid,
        update_existing=update_existing,
        dry_run=dry_run,
    )
    partial = bool(report["failures"]) or bool(report["warnings"])
    return report, "data", 1 if partial else 0
