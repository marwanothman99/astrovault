"""Network transfer estimates and archive-replication queue plans.

Exact ceiling seconds: ``bytes * 8`` bits over the effective
throughput, where effective throughput is the stated megabits, else
the latest ok check's measured throughput, else nominal bandwidth,
scaled by an efficiency in basis points for protocol overhead. The
queue plan prices products sequentially over one link in the given
order; it is an estimate only and writes nothing. Withdrawn products
hold nothing to replicate and are refused.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_facilities as vf
from astrovault.errors import conflict, refuse
from astrovault.store import Row, Store


def _effective_throughput(store: Store, link: Row, throughput_mbps: int | None) -> tuple[int, str]:
    """Stated throughput, else latest ok check, else nominal bandwidth."""
    if throughput_mbps is not None:
        stated = vn.require_int(
            throughput_mbps,
            "throughput_mbps",
            minimum=0,
            maximum=vf.NETWORK_MAX_BANDWIDTH_MBPS,
        )
        return stated, "stated"
    latest = store.query_one(
        "SELECT throughput_mbps FROM link_checks WHERE network_link_code = ? "
        "AND ok = 1 ORDER BY checked_at DESC, id DESC LIMIT 1",
        (link["code"],),
    )
    if latest is not None:
        return int(latest["throughput_mbps"]), "latest_ok_check"
    return int(link["bandwidth_mbps"]), "bandwidth"


def transfer_seconds(size_bytes: int, throughput_mbps: int, efficiency_bps: int) -> int:
    """Ceiling seconds for ``size_bytes`` at the effective throughput.

    Exact integer arithmetic: bits over megabits-per-second scaled by
    efficiency basis points, rounded up so the estimate never promises
    an earlier finish than the arithmetic allows. Zero bytes take zero
    seconds even at zero throughput; positive bytes at zero effective
    throughput are refused by the caller.
    """
    if size_bytes == 0:
        return 0
    numerator = size_bytes * 8 * 10_000
    denominator = throughput_mbps * 1_000_000 * efficiency_bps
    return -(-numerator // denominator)


def _transfer_plan(
    store: Store,
    *,
    network_link_code: str,
    throughput_mbps: int | None,
    efficiency_bps: int,
) -> tuple[Row, int, str, int]:
    link = store.fetch(
        "network_links", vt.require_code(network_link_code, "network_link_code"), "network_link"
    )
    efficiency = vn.require_int(efficiency_bps, "efficiency_bps", minimum=1, maximum=10_000)
    throughput, source = _effective_throughput(store, link, throughput_mbps)
    if throughput == 0:
        raise conflict(
            "network_throughput_zero",
            f"network link {link['code']} has zero effective throughput "
            f"({source}); no transfer estimate is possible",
        )
    return link, throughput, source, efficiency


def transfer_estimate(
    store: Store,
    *,
    network_link_code: str,
    size_bytes: int | None = None,
    product_code: str | None = None,
    throughput_mbps: int | None = None,
    efficiency_bps: int = vf.NETWORK_DEFAULT_EFFICIENCY_BPS,
) -> dict[str, object]:
    """Estimate one transfer by byte count or by product size."""
    product_code = vt.optional_code(product_code, "product_code")
    if (size_bytes is None) == (product_code is None):
        raise refuse("transfer_size_required", "give exactly one of --bytes or --product")
    if product_code is not None:
        product = store.fetch("data_products", product_code, "product")
        size = int(product["size_bytes"])
    else:
        size = vn.require_int(size_bytes, "size_bytes", minimum=0, maximum=10**18)
    link, throughput, source, efficiency = _transfer_plan(
        store,
        network_link_code=network_link_code,
        throughput_mbps=throughput_mbps,
        efficiency_bps=efficiency_bps,
    )
    return {
        "network_link_code": link["code"],
        "product_code": product_code,
        "size_bytes": size,
        "throughput_mbps": throughput,
        "throughput_source": source,
        "efficiency_bps": efficiency,
        "estimated_seconds": transfer_seconds(size, throughput, efficiency),
    }


def transfer_queue_plan(
    store: Store,
    *,
    network_link_code: str,
    product_codes: tuple[str, ...],
    throughput_mbps: int | None = None,
    efficiency_bps: int = vf.NETWORK_DEFAULT_EFFICIENCY_BPS,
) -> dict[str, object]:
    """Sequential archive-replication queue estimate over one link.

    Products transfer one after another in the given order; each row
    carries its own ceiling seconds and the cumulative finish offset.
    Withdrawn products hold nothing to replicate and are refused.
    """
    codes = tuple(vt.require_code(item, "product_code") for item in product_codes)
    if not codes:
        raise refuse("transfer_queue_empty", "give at least one --product to plan")
    if len(set(codes)) != len(codes):
        raise refuse("transfer_queue_duplicate", "a product appears twice in the queue")
    link, throughput, source, efficiency = _transfer_plan(
        store,
        network_link_code=network_link_code,
        throughput_mbps=throughput_mbps,
        efficiency_bps=efficiency_bps,
    )
    items: list[Row] = []
    cumulative = 0
    total_bytes = 0
    for code in codes:
        product = store.fetch("data_products", code, "product")
        if product["status"] == "withdrawn":
            raise conflict(
                "product_withdrawn",
                f"product {code} is withdrawn; it holds nothing to replicate",
            )
        size = int(product["size_bytes"])
        seconds = transfer_seconds(size, throughput, efficiency)
        cumulative += seconds
        total_bytes += size
        items.append(
            {
                "product_code": code,
                "size_bytes": size,
                "estimated_seconds": seconds,
                "cumulative_seconds": cumulative,
            }
        )
    return {
        "network_link_code": link["code"],
        "throughput_mbps": throughput,
        "throughput_source": source,
        "efficiency_bps": efficiency,
        "products": len(items),
        "total_bytes": total_bytes,
        "total_estimated_seconds": cumulative,
        "items": items,
    }
