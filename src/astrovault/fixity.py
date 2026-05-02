"""Fixity audits: verifying copies still match what was archived.

An audit runs against one preservation policy and checks the copies
of archived products assigned to it that are due: never checked, or
last checked longer ago than the policy's fixity interval
(``--all`` checks every copy regardless). Two modes:

- **Metadata-only** (no root): the copy's snapshot size and checksum
  are compared with the product row, and the checksum must still be
  well-formed lowercase SHA-256. This catches ledger/product drift;
  it cannot see the file, because product files are references.
- **File mode** (``--root DIR``): each product's ``file_path`` is
  resolved under the root (a path escaping the root is a mismatch,
  never followed), a missing file is ``missing``, and a present file
  is really hashed: SHA-256 and byte size must equal the copy
  snapshot. The snapshot, not the product row, is the copy's truth;
  product-row tampering is archive verify's snapshot check.

Every checked copy records its verdict and check stamp. The audit
row is written ``running`` before any file is read, so a crash
leaves an honest unfinished audit; an unreadable file fails the
audit (counts so far persisted) with a typed environment error.
Mismatches and missing copies make the result not-ok: the CLI
prints the full report and exits 1.
"""

from __future__ import annotations

import hashlib
from datetime import timedelta
from pathlib import Path

from astrovault.errors import unusable
from astrovault.registry_list import page_bounds
from astrovault.registry_shapes import read_shapes
from astrovault.registry_write import ensure_absent, insert_row, update_row
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime, utc_now
from astrovault.validation_text import is_sha256, optional_text, require_actor_code, require_code
from astrovault.vocab_registry import FIXITY_AUDIT_STATUSES

_CHUNK = 1024 * 1024

get_audit, list_audits = read_shapes(
    "fixity_audits",
    "fixity_audit",
    FIXITY_AUDIT_STATUSES,
    ("code",),
    filters=(("policy_code", None),),
)


def _metadata_verdict(copy: Row) -> tuple[str, str]:
    if not is_sha256(copy["checksum_sha256"]):
        return "mismatch", "copy checksum is not lowercase sha256"
    if int(copy["size_bytes"]) != int(copy["product_size_bytes"]):
        return "mismatch", "copy size snapshot disagrees with the product row"
    if copy["checksum_sha256"] != copy["product_checksum_sha256"]:
        return "mismatch", "copy checksum snapshot disagrees with the product row"
    return "ok", "snapshot agrees with the product row"


def _file_verdict(copy: Row, root: Path) -> tuple[str, str]:
    candidate = (root / str(copy["file_path"])).resolve()
    if root not in candidate.parents and candidate != root:
        return "mismatch", "file path escapes the audit root"
    if not candidate.exists():
        return "missing", "file not found under the audit root"
    if not candidate.is_file():
        return "mismatch", "path under the audit root is not a file"
    digest = hashlib.sha256()
    size = 0
    with candidate.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
            size += len(chunk)
    if size != int(copy["size_bytes"]):
        return "mismatch", f"file is {size} bytes, copy snapshot {copy['size_bytes']}"
    if digest.hexdigest() != copy["checksum_sha256"]:
        return "mismatch", "file sha256 disagrees with the copy snapshot"
    return "ok", "file sha256 and size match the copy snapshot"


def _close_audit(
    store: Store,
    code: str,
    *,
    actor: str,
    status: str,
    stamp: str,
    verdicts: list[tuple[Row, str, str]],
) -> dict[str, int]:
    counts = {"ok": 0, "mismatch": 0, "missing": 0}
    with store.transaction():
        for copy, verdict, _detail in verdicts:
            counts[verdict] += 1
            store.conn.execute(
                "UPDATE product_copies SET fixity_status = ?, "
                "last_fixity_check_at = ?, updated_at = ? WHERE id = ?",
                (verdict, stamp, stamp, copy["id"]),
            )
        update_row(
            store,
            "fixity_audits",
            code,
            status=status,
            finished_at=stamp,
            checked_count=len(verdicts),
            ok_count=counts["ok"],
            mismatch_count=counts["mismatch"],
            missing_count=counts["missing"],
        )
        store.audit_action(
            actor,
            f"fixity.{status}",
            code,
            checked=len(verdicts),
            ok=counts["ok"],
            mismatch=counts["mismatch"],
            missing=counts["missing"],
        )
    return counts


def run_fixity_audit(
    store: Store,
    *,
    actor: str,
    code: str,
    policy_code: str,
    root: str | None = None,
    check_all: bool = False,
    at: str | None = None,
    limit: int = 100,
    notes: str = "",
) -> dict[str, object]:
    """Run one fixity audit; see the module docstring for the modes."""
    actor, code = require_actor_code(actor, code)
    policy_code = require_code(policy_code, "policy_code")
    notes = optional_text(notes, "notes")
    limit, _offset = page_bounds(limit, 0)
    root_path: Path | None = None
    if root is not None:
        root_path = Path(root).expanduser().resolve()
        if not root_path.is_dir():
            raise unusable("fixity_root_unusable", f"fixity audit root is not a directory: {root}")
    moment = parse_datetime(at, "at") if at else utc_now()
    stamp = format_datetime(moment)
    with store.transaction():
        policy = store.fetch("preservation_policies", policy_code, "preservation_policy")
        ensure_absent(store, "fixity_audits", code, "fixity_audit")
        cutoff = format_datetime(moment - timedelta(days=int(policy["fixity_interval_days"])))
        copies = store.query(
            "SELECT c.*, p.file_path AS file_path, p.size_bytes AS product_size_bytes, "
            "p.checksum_sha256 AS product_checksum_sha256 "
            "FROM product_copies c JOIN data_products p ON p.code = c.product_code "
            "WHERE p.status = 'archived' AND p.preservation_policy_code = ? "
            "AND (? = 1 OR c.last_fixity_check_at IS NULL "
            "OR c.last_fixity_check_at < ?) "
            "ORDER BY c.product_code, c.archive_location_code",
            (policy_code, 1 if check_all else 0, cutoff),
        )
        insert_row(
            store,
            "fixity_audits",
            {
                "code": code,
                "policy_code": policy_code,
                "status": "running",
                "root_path": str(root_path) if root_path else None,
                "started_by": actor,
                "started_at": stamp,
                "finished_at": None,
                "notes": notes,
                "created_at": stamp,
                "updated_at": stamp,
            },
        )
        store.audit_action(
            actor,
            "fixity.start",
            code,
            policy=policy_code,
            mode="files" if root_path else "metadata",
            due=len(copies),
        )
    verdicts: list[tuple[Row, str, str]] = []
    try:
        for copy in copies:
            verdict, detail = (
                _file_verdict(copy, root_path) if root_path else _metadata_verdict(copy)
            )
            verdicts.append((copy, verdict, detail))
    except OSError as exc:
        _close_audit(store, code, actor=actor, status="failed", stamp=stamp, verdicts=verdicts)
        raise unusable(
            "fixity_read_failed", f"fixity audit {code} could not read a file: {exc}"
        ) from exc
    counts = _close_audit(
        store, code, actor=actor, status="completed", stamp=stamp, verdicts=verdicts
    )
    audit = get_audit(store, code)
    results = [
        {
            "product_code": copy["product_code"],
            "archive_location_code": copy["archive_location_code"],
            "copy_role": copy["copy_role"],
            "fixity_status": verdict,
            "detail": detail,
        }
        for copy, verdict, detail in verdicts[:limit]
    ]
    return {
        **audit,
        "ok": counts["mismatch"] == 0 and counts["missing"] == 0,
        "mode": "files" if root_path else "metadata",
        "results": results,
        "results_total": len(verdicts),
    }
