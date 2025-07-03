"""Publication links and acknowledgement generation.

The network seed gives proposal prop-1 (cycle-2027a) allocated on
tel-1 (Reflector One) at Cerro Alto, so the exact acknowledgement is
hand-computable. Missing proposal/grant/facility links warn and flip
``ok`` false while still rendering deterministic text.
"""

from astrovault import products, releases
from astrovault import publication_links as links
from astrovault.errors import ConflictError, NotFoundError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_grants import make_grant, make_source
from tests.test_publications import make_publication
from tests.test_runs import book


def seed_linked(store: Store) -> None:
    make_publication(store)
    allocation = store.query_one("SELECT id FROM allocations ORDER BY id LIMIT 1")
    assert allocation is not None
    book(store, int(allocation["id"]))
    products.create_product(
        store,
        actor=ACTOR,
        code="prod-1",
        product_type="reduced",
        pipeline_name="reduce",
        pipeline_version="2.0",
        file_path="data/prod-1.fits",
        size_bytes=1024,
        checksum_sha256="a" * 64,
        run_code="run-1",
    )
    releases.create_release(
        store, actor=ACTOR, code="dr-1", name="Data Release 1", version_label="DR1"
    )
    make_source(store)
    make_grant(store)


def test_link_unlink_all_kinds(network_store: Store) -> None:
    seed_linked(network_store)
    for kind, target in (
        ("proposal", "prop-1"),
        ("product", "prod-1"),
        ("release", "dr-1"),
        ("grant", "grant-1"),
    ):
        row = links.link_publication(
            network_store, actor=ACTOR, code="pub-1", kind=kind, target_code=target
        )
        assert row["linked"] is True and row["kind"] == kind
        with raises_code(ConflictError, "publication_link_exists"):
            links.link_publication(
                network_store, actor=ACTOR, code="pub-1", kind=kind, target_code=target
            )
    grouped = links.publication_links(network_store, "pub-1")
    assert grouped["total_links"] == 4
    proposals = grouped["proposals"]
    assert isinstance(proposals, list) and proposals[0]["code"] == "prop-1"
    assert proposals[0]["detail"] == "cycle-2027a"
    removed = links.unlink_publication(
        network_store, actor=ACTOR, code="pub-1", kind="product", target_code="prod-1"
    )
    assert removed["linked"] is False
    with raises_code(NotFoundError, "publication_link_not_found"):
        links.unlink_publication(
            network_store, actor=ACTOR, code="pub-1", kind="product", target_code="prod-1"
        )
    with raises_code(NotFoundError, "proposal_not_found"):
        links.link_publication(
            network_store, actor=ACTOR, code="pub-1", kind="proposal", target_code="ghost-1"
        )
    with raises_code(ValidationError, "invalid_choice"):
        links.link_publication(
            network_store, actor=ACTOR, code="pub-1", kind="telescope", target_code="tel-1"
        )
    with raises_code(NotFoundError, "publication_not_found"):
        links.publication_links(network_store, "pub-ghost")


def test_acknowledgement_exact_text(network_store: Store) -> None:
    seed_linked(network_store)
    links.link_publication(
        network_store, actor=ACTOR, code="pub-1", kind="proposal", target_code="prop-1"
    )
    links.link_publication(
        network_store, actor=ACTOR, code="pub-1", kind="grant", target_code="grant-1"
    )
    report = links.acknowledgement(network_store, "pub-1")
    assert report["ok"] is True and report["warnings"] == []
    assert report["acknowledgement"] == (
        "This work is based on observations obtained with Cerro Alto "
        "(Reflector One) under proposal(s) prop-1 (cycle-2027a). "
        "Support from grant(s) grant-1 (National Science Foundation) "
        "is gratefully acknowledged."
    )
    custom = links.acknowledgement(
        network_store,
        "pub-1",
        template="{title} [{publication}] used {telescopes} at {facilities}.",
    )
    assert custom["acknowledgement"] == (
        "Transits of a Distant World [pub-1] used Reflector One at Cerro Alto."
    )


def test_acknowledgement_missing_links_warn(network_store: Store) -> None:
    make_publication(network_store)
    report = links.acknowledgement(network_store, "pub-1")
    assert report["ok"] is False
    assert report["warnings"] == [
        "no linked proposals",
        "no linked grants",
        "no facility reached through linked proposal allocations",
    ]
    assert "none recorded" in str(report["acknowledgement"])
    # Proposal without allocation: facility still missing.
    links.link_publication(
        network_store, actor=ACTOR, code="pub-1", kind="proposal", target_code="prop-1"
    )
    network_store.conn.execute("DELETE FROM allocations")
    report = links.acknowledgement(network_store, "pub-1")
    assert report["warnings"] == [
        "no linked grants",
        "no facility reached through linked proposal allocations",
    ]
    with raises_code(ValidationError, "invalid_template"):
        links.acknowledgement(network_store, "pub-1", template="Thanks {sponsor}.")
    with raises_code(ValidationError, "invalid_template"):
        links.acknowledgement(network_store, "pub-1", template="Thanks {proposals.")
