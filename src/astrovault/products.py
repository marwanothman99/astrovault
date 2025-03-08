"""Data products: files a pipeline produced from exposures and runs.

A product records its provenance (an exposure, a run, or both — when both
are given they must agree; when only an exposure is given the run is
derived from it), the pipeline name and version that made it, its exact
size in bytes and SHA-256 checksum, an optional proprietary-until embargo
date, and the actor who created it. Without an explicit embargo the
cycle's proprietary-period policy computes one from the observation
date (explicit date wins; see ``data_rights.py``). ``derived_from`` links a product to
the product it was made from, forming a lineage chain: self-reference is
refused, raw products have no parent, deriving from a withdrawn product is
refused, and the ancestor walk is depth-bounded and cycle-checked so a
corrupt chain surfaces as a typed error instead of a hang.

Lifecycle: ``produced -> validated -> archived -> withdrawn`` (withdrawal
is also possible before archiving). Validation lives here; archiving and
withdrawing live in :mod:`astrovault.archive` because they move capacity.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.declarations_registry import (
    PRODUCT_STATUSES,
    PRODUCT_TRANSITIONS,
    PRODUCT_TYPES,
)
from astrovault.errors import conflict, refuse, state
from astrovault.exposures import resolve_exposure_run
from astrovault.registry_shapes import read_shapes
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    optional_date,
    parse_date,
)
from astrovault.validation_numbers import (
    require_id,
    require_int,
)
from astrovault.validation_text import (
    optional_code,
    optional_text,
    require_actor_code,
    require_choice,
    require_code,
    require_sha256,
    require_text,
)

MAX_SIZE_BYTES = 10**15
MAX_LINEAGE_DEPTH = 100


def _check_lineage(store: Store, code: str, derived_from_code: str) -> None:
    """Walk ancestors of the parent: bounded, cycle-checked, no self-loop."""
    seen = {code}
    current: str | None = derived_from_code
    depth = 0
    while current is not None:
        if current in seen:
            raise conflict("lineage_cycle", f"lineage cycle detected at product {current}")
        seen.add(current)
        depth += 1
        if depth > MAX_LINEAGE_DEPTH:
            raise conflict(
                "lineage_too_deep", f"lineage chain exceeds {MAX_LINEAGE_DEPTH} products"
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
    actor, code = require_actor_code(actor, code)
    product_type = require_choice(product_type, PRODUCT_TYPES, "product_type")
    pipeline_name = require_text(pipeline_name, "pipeline_name", max_length=200)
    pipeline_version = require_text(pipeline_version, "pipeline_version", max_length=64)
    file_path = require_text(file_path, "file_path", max_length=1000)
    size_bytes = require_int(size_bytes, "size_bytes", minimum=0, maximum=MAX_SIZE_BYTES)
    checksum = require_sha256(checksum_sha256)
    if exposure_id is not None:
        exposure_id = require_id(exposure_id, "exposure_id")
    run_code = optional_code(run_code, "run_code")
    embargo = optional_date(proprietary_until, "proprietary_until")
    derived_from_code = optional_code(derived_from_code, "derived_from_code")
    notes = optional_text(notes, "notes")
    if exposure_id is None and run_code is None:
        raise refuse(
            "provenance_required", "a product needs provenance: give --exposure, --run, or both"
        )
    if derived_from_code == code:
        raise refuse("lineage_self_reference", f"product {code} cannot be derived from itself")
    if product_type == "raw" and derived_from_code is not None:
        raise refuse(
            "raw_product_has_parent", "raw products are originals and have no derived_from parent"
        )
    with store.transaction():
        rc.ensure_absent(store, "data_products", code, "product")
        exposure, run_code = resolve_exposure_run(
            store, exposure_id, run_code, mismatch_code="product_run_mismatch"
        )
        assert run_code is not None  # noqa: S101 - provenance checked above
        store.fetch("observing_runs", run_code, "run")
        if embargo is None:
            from astrovault.data_rights import computed_embargo

            embargo = computed_embargo(store, run_code=run_code, exposure=exposure)
        if derived_from_code is not None:
            parent = store.fetch("data_products", derived_from_code, "product")
            if parent["status"] == "withdrawn":
                raise conflict(
                    "parent_product_withdrawn",
                    f"parent product {derived_from_code} is withdrawn; "
                    "nothing derives from a withdrawn product",
                )
            _check_lineage(store, code, derived_from_code)
        rc.insert_row(
            store,
            "data_products",
            {
                "code": code,
                "exposure_id": exposure_id,
                "run_code": run_code,
                "product_type": product_type,
                "pipeline_name": pipeline_name,
                "pipeline_version": pipeline_version,
                "file_path": file_path,
                "size_bytes": size_bytes,
                "checksum_sha256": checksum,
                "status": "produced",
                "proprietary_until": embargo,
                "derived_from_code": derived_from_code,
                "created_by": actor,
                "notes": notes,
            },
        )
        store.audit_action(
            actor,
            "product.create",
            code,
            type=product_type,
            run=run_code,
            derived_from=derived_from_code,
            proprietary_until=embargo,
        )
        return store.fetch("data_products", code, "product")


get_product, list_products = read_shapes(
    "data_products",
    "product",
    PRODUCT_STATUSES,
    ("code", "pipeline_name", "file_path"),
    filters=(("product_type", PRODUCT_TYPES), ("run_code", None)),
)


def validate_product(store: Store, *, actor: str, code: str) -> Row:
    """produced -> validated: the pipeline output passed quality checks."""
    return rc.set_status(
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
    code = require_code(code)
    product = store.fetch("data_products", code, "product")
    ancestors: list[Row] = []
    seen = {code}
    current = product["derived_from_code"]
    while current is not None:
        if str(current) in seen:
            raise conflict("lineage_cycle", f"lineage cycle detected at product {current}")
        if len(ancestors) >= MAX_LINEAGE_DEPTH:
            raise conflict(
                "lineage_too_deep", f"lineage chain exceeds {MAX_LINEAGE_DEPTH} products"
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
    on = parse_date(on_date, "on_date")
    product = get_product(store, code)
    if product["status"] == "withdrawn":
        raise state("product_withdrawn", f"product {code} is withdrawn")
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
