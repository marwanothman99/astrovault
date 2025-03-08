"""Release manifests: deterministic checksum text, verify, summary.

The manifest is canonical JSON — release code, version label, DOI,
and items sorted by product code with each product's SHA-256 checksum
and byte size — so the same item set always produces byte-identical
text. Its SHA-256 is stored at publication (see ``releases``);
verification recomputes it from the current product rows, so later
tampering with a checksum or size is detected. A release that was
never published has nothing stored to verify against; that and a
mismatch are both ``verified`` false (exit 1 at the CLI). A withdrawn
release that had been published still verifies.

The canonical manifest for a two-item release looks like::

    {"doi":"10.12345/astrovault.dr1","items":[{"checksum_sha256":"…",
    "product_code":"prod-a","size_bytes":100},{"checksum_sha256":"…",
    "product_code":"prod-b","size_bytes":200}],"release":"dr1",
    "version_label":"DR1"}

written as one line with sorted keys, compact separators, and a
trailing newline. Item order in the database, insertion order, and
the actor who added each item do not affect the bytes; changing a
product checksum, a byte size, the version label, or the DOI does.
"""

from __future__ import annotations

import hashlib
import json

from astrovault.declarations_funding_releases import RELEASE_STATUSES
from astrovault.store import Row, Store
from astrovault.validation_text import require_code


def release_item_rows(store: Store, release_code: str) -> list[Row]:
    """Release items joined to their products, sorted by product code."""
    return store.query(
        "SELECT i.release_code, i.product_code, i.added_by, i.added_at, "
        "p.status AS product_status, p.product_type, p.file_path, "
        "p.size_bytes, p.checksum_sha256, p.proprietary_until "
        "FROM release_items i JOIN data_products p ON p.code = i.product_code "
        "WHERE i.release_code = ? ORDER BY i.product_code",
        (release_code,),
    )


def _manifest(store: Store, release: Row) -> tuple[list[Row], str, str]:
    """Items, canonical manifest text, and its SHA-256, deterministically."""
    items = release_item_rows(store, str(release["code"]))
    payload = {
        "release": release["code"],
        "version_label": release["version_label"],
        "doi": release["doi"],
        "items": [
            {
                "product_code": item["product_code"],
                "checksum_sha256": item["checksum_sha256"],
                "size_bytes": item["size_bytes"],
            }
            for item in items
        ],
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n"
    return items, text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def manifest_digest(store: Store, release: Row) -> tuple[list[Row], str]:
    """Items plus manifest SHA-256, for publication."""
    items, _text, digest = _manifest(store, release)
    return items, digest


def release_manifest(store: Store, code: str) -> dict[str, object]:
    """The deterministic manifest for a release in any status."""
    release = store.fetch("data_releases", require_code(code), "release")
    items, text, digest = _manifest(store, release)
    stored = release["manifest_sha256"]
    return {
        "code": release["code"],
        "status": release["status"],
        "version_label": release["version_label"],
        "doi": release["doi"],
        "item_count": len(items),
        "total_bytes": sum(int(item["size_bytes"]) for item in items),
        "items": items,
        "manifest": text,
        "manifest_sha256": digest,
        "stored_manifest_sha256": stored,
        "matches_stored": None if stored is None else stored == digest,
    }


def verify_release(store: Store, code: str) -> dict[str, object]:
    """Recompute the manifest and compare with the stored checksum.

    A release that was never published has nothing stored to verify
    against; that and a mismatch are both ``verified`` false (exit 1).
    A withdrawn release that had been published still verifies.
    """
    manifest = release_manifest(store, code)
    stored = manifest["stored_manifest_sha256"]
    verified = stored is not None and stored == manifest["manifest_sha256"]
    return {
        "code": manifest["code"],
        "status": manifest["status"],
        "verified": verified,
        "reason": "" if verified else "not_published" if stored is None else "manifest_mismatch",
        "stored_manifest_sha256": stored,
        "computed_manifest_sha256": manifest["manifest_sha256"],
        "item_count": manifest["item_count"],
        "total_bytes": manifest["total_bytes"],
    }


def release_summary(store: Store) -> dict[str, object]:
    """Release counts by status plus published/embargoed item totals."""
    by_status = {
        str(row["status"]): int(row["n"])
        for row in store.query("SELECT status, COUNT(*) AS n FROM data_releases GROUP BY status")
    }
    totals = store.query_one(
        "SELECT (SELECT COUNT(*) FROM release_items) AS items, "
        "(SELECT COUNT(*) FROM release_items i "
        "JOIN data_releases r ON r.code = i.release_code "
        "WHERE r.status = 'published') AS published_items, "
        "(SELECT COALESCE(SUM(p.size_bytes), 0) FROM release_items i "
        "JOIN data_releases r ON r.code = i.release_code "
        "JOIN data_products p ON p.code = i.product_code "
        "WHERE r.status = 'published') AS published_bytes, "
        "(SELECT COUNT(*) FROM release_items i "
        "JOIN data_releases r ON r.code = i.release_code "
        "JOIN data_products p ON p.code = i.product_code "
        "WHERE r.status = 'frozen' AND p.proprietary_until IS NOT NULL "
        "AND p.proprietary_until >= date('now')) AS frozen_embargoed_items"
    )
    return {
        "by_status": {status: by_status.get(status, 0) for status in RELEASE_STATUSES},
        "release_count": sum(by_status.values()),
        "published_releases": by_status.get("published", 0),
        "items": int(totals["items"]) if totals else 0,
        "published_items": int(totals["published_items"]) if totals else 0,
        "published_bytes": int(totals["published_bytes"]) if totals else 0,
        "frozen_embargoed_items": int(totals["frozen_embargoed_items"]) if totals else 0,
    }
