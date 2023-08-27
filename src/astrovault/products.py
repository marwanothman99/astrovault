"""Data products: files a pipeline produced from exposures and runs.

A product records its provenance (an exposure, a run, or both — when both
are given they must agree; when only an exposure is given the run is
derived from it), the pipeline name and version that made it, its exact
size in bytes and SHA-256 checksum, an optional proprietary-until embargo
date, and the actor who created it. ``derived_from`` links a product to
the product it was made from, forming a lineage chain: self-reference is
refused, raw products have no parent, deriving from a withdrawn product is
refused, and the ancestor walk is depth-bounded and cycle-checked so a
corrupt chain surfaces as a typed error instead of a hang.

Lifecycle: ``produced -> validated -> archived -> withdrawn`` (withdrawal
is also possible before archiving). Validation lives here; archiving and
withdrawing live in :mod:`astrovault.archive` because they move capacity.
"""

from __future__ import annotations

from astrovault import validation as v
from astrovault.declarations import PRODUCT_STATUSES, PRODUCT_TRANSITIONS, PRODUCT_TYPES
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.registry_common import Page, ensure_absent, list_entities, now_text, set_status
from astrovault.store import Row, Store

MAX_SIZE_BYTES = 10**15
MAX_LINEAGE_DEPTH = 100


def _check_lineage(store: Store, code: str, derived_from_code: str) -> None:
    """Walk ancestors of the parent: bounded, cycle-checked, no self-loop."""
    seen = {code}
    current: str | None = derived_from_code
    depth = 0
    while current is not None:
        if current in seen:
            raise ConflictError(
                f"lineage cycle detected at product {current}", code="lineage_cycle"
            )
        seen.add(current)
        depth += 1
        if depth > MAX_LINEAGE_DEPTH:
            raise ConflictError(
                f"lineage chain exceeds {MAX_LINEAGE_DEPTH} products",
                code="lineage_too_deep",
            )
        parent = store.query_one(
            "SELECT derived_from_code FROM data_products WHERE code = ?", (current,)
        )
        current = (
            str(parent["derived_from_code"]) if parent and parent["derived_from_code"] else None
        )


def create_product(
    store: Store,
    *,
    actor: str,
    code: str,
    product_type: str,
    pipeline_name: str,
    pipeline_version: str,
    file_path: str,
    size_bytes: int,
    checksum_sha256: str,
    exposure_id: int | None = None,
    run_code: str | None = None,
    proprietary_until: str | None = None,
    derived_from_code: str | None = None,
    notes: str = "",
) -> Row:
    actor = v.require_actor(actor)
    code = v.require_code(code)
    product_type = v.require_choice(product_type, PRODUCT_TYPES, "product_type")
    pipeline_name = v.require_text(pipeline_name, "pipeline_name", max_length=200)
    pipeline_version = v.require_text(pipeline_version, "pipeline_version", max_length=64)
    file_path = v.require_text(file_path, "file_path", max_length=1000)
    size_bytes = v.require_int(size_bytes, "size_bytes", minimum=0, maximum=MAX_SIZE_BYTES)
    checksum = v.require_sha256(checksum_sha256)
    if exposure_id is not None:
        exposure_id = v.require_int(exposure_id, "exposure_id", minimum=1, maximum=10**12)
    run_code = v.require_code(run_code, "run_code") if run_code else None
    embargo = (
        v.parse_date(proprietary_until, "proprietary_until").isoformat()
        if proprietary_until
        else None
    )
    derived_from_code = (
        v.require_code(derived_from_code, "derived_from_code") if derived_from_code else None
    )
    notes = v.optional_text(notes, "notes")
    if exposure_id is None and run_code is None:
        raise ValidationError(
            "a product needs provenance: give --exposure, --run, or both",
            code="provenance_required",
        )
    if derived_from_code == code:
        raise ValidationError(
            f"product {code} cannot be derived from itself", code="lineage_self_reference"
        )
    if product_type == "raw" and derived_from_code is not None:
        raise ValidationError(
            "raw products are originals and have no derived_from parent",
            code="raw_product_has_parent",
        )
    with store.transaction():
        ensure_absent(store, "data_products", code, "product")
        if exposure_id is not None:
            exposure = store.query_one("SELECT * FROM exposures WHERE id = ?", (exposure_id,))
            if exposure is None:
                raise NotFoundError(f"exposure not found: {exposure_id}", code="exposure_not_found")
            if run_code is not None and exposure["run_code"] != run_code:
                raise ConflictError(
                    f"exposure {exposure_id} belongs to run {exposure['run_code']}, "
                    f"not {run_code}",
                    code="product_run_mismatch",
                )
            run_code = str(exposure["run_code"])
        if run_code is not None:
            store.fetch("observing_runs", run_code, "run")
        if derived_from_code is not None:
            parent = store.fetch("data_products", derived_from_code, "product")
            if parent["status"] == "withdrawn":
                raise ConflictError(
                    f"parent product {derived_from_code} is withdrawn; "
                    "nothing derives from a withdrawn product",
                    code="parent_product_withdrawn",
                )
            _check_lineage(store, code, derived_from_code)
        stamp = now_text()
        store.conn.execute(
            "INSERT INTO data_products(code, exposure_id, run_code, product_type, "
            "pipeline_name, pipeline_version, file_path, size_bytes, checksum_sha256, "
            "status, proprietary_until, derived_from_code, created_by, notes, "
            "created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'produced', ?, ?, ?, ?, ?, ?)",
            (
                code,
                exposure_id,
                run_code,
                product_type,
                pipeline_name,
                pipeline_version,
                file_path,
                size_bytes,
                checksum,
                embargo,
                derived_from_code,
                actor,
                notes,
                stamp,
                stamp,
            ),
        )
        store.audit(
            actor,
            "product.create",
            "product",
            code,
            {"type": product_type, "run": run_code, "derived_from": derived_from_code},
        )
        return store.fetch("data_products", code, "product")


def get_product(store: Store, code: str) -> Row:
    return store.fetch("data_products", v.require_code(code), "product")


def list_products(
    store: Store,
    *,
    product_type: str | None = None,
    run_code: str | None = None,
    page: Page | None = None,
) -> tuple[list[Row], int]:
    if product_type is not None:
        product_type = v.require_choice(product_type, PRODUCT_TYPES, "product_type")
    if run_code is not None:
        run_code = v.require_code(run_code, "run_code")
    return list_entities(
        store,
        "data_products",
        statuses=PRODUCT_STATUSES,
        search_columns=("code", "pipeline_name", "file_path"),
        page=page,
        filters=(("product_type", product_type), ("run_code", run_code)),
    )


def validate_product(store: Store, *, actor: str, code: str) -> Row:
    """produced -> validated: the pipeline output passed quality checks."""
    return set_status(
        store,
        actor=actor,
        table="data_products",
        label="product",
        code=code,
        status="validated",
        statuses=PRODUCT_STATUSES,
        transitions=PRODUCT_TRANSITIONS,
        audit_action="product.validate",
    )


def product_lineage(store: Store, code: str) -> dict[str, object]:
    """The product plus its ancestor chain, nearest parent first."""
    code = v.require_code(code)
    product = store.fetch("data_products", code, "product")
    ancestors: list[Row] = []
    seen = {code}
    current = product["derived_from_code"]
    while current is not None:
        if str(current) in seen:
            raise ConflictError(
                f"lineage cycle detected at product {current}", code="lineage_cycle"
            )
        if len(ancestors) >= MAX_LINEAGE_DEPTH:
            raise ConflictError(
                f"lineage chain exceeds {MAX_LINEAGE_DEPTH} products", code="lineage_too_deep"
            )
        seen.add(str(current))
        parent = store.fetch("data_products", str(current), "product")
        ancestors.append(parent)
        current = parent["derived_from_code"]
    return {"product": product, "ancestors": ancestors, "depth": len(ancestors)}


def product_access(store: Store, code: str, *, on_date: str) -> dict[str, object]:
    """Whether a product is public on a date, embargoed, or withdrawn.

    Public means the proprietary period has ended (``on_date`` is after
    ``proprietary_until``, or there is no embargo). A withdrawn product is
    a negative answer: :class:`StateError` (exit 1), never a quiet row.
    """
    on = v.parse_date(on_date, "on_date")
    product = get_product(store, code)
    if product["status"] == "withdrawn":
        raise StateError(f"product {code} is withdrawn", code="product_withdrawn")
    embargo = product["proprietary_until"]
    public = embargo is None or on.isoformat() > str(embargo)
    return {
        "code": product["code"],
        "status": product["status"],
        "proprietary_until": embargo,
        "on_date": on.isoformat(),
        "access": "public" if public else "embargoed",
        "public": public,
    }
