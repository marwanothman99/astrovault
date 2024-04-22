"""Seed-size sanity: 2,000 domain-legal runs and exposures.

The bulk helper drives the real domain creators (validation, conflict
checks, audit) inside one outer transaction, so the seeded database is
exactly what the CLI could have produced, only faster to build. Every
report must then complete with exact counts — no truncation, no
per-row query blow-up that changes results.
"""

from datetime import datetime, timedelta, timezone

from astrovault import (
    allocations,
    cycles,
    exposures,
    instruments,
    people,
    proposals,
    reviews,
    run_targets,
    runs,
    sites,
    targets,
    telescopes,
)
from astrovault.reports_archive import archive_report
from astrovault.reports_billing import billing_report
from astrovault.reports_common import ReportWindow
from astrovault.reports_observers import observers_report
from astrovault.reports_proposals import proposals_report
from astrovault.reports_safety import safety_report
from astrovault.reports_utilisation import utilisation_report
from astrovault.store import Store

ACTOR = "ops"
COUNT = 2000


def _fmt(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def seed_bulk(store: Store, count: int = COUNT) -> None:
    sites.create_site(
        store,
        actor=ACTOR,
        code="site-a",
        name="A",
        latitude_deg=-30.0,
        longitude_deg=-70.0,
        elevation_m=2000.0,
    )
    telescopes.create_telescope(
        store,
        actor=ACTOR,
        code="tel-1",
        site_code="site-a",
        name="T",
        aperture_m=2.0,
        focal_ratio=8.0,
        mount_type="equatorial",
    )
    instruments.create_instrument(store, actor=ACTOR, code="cam-1", name="C", kind="imager")
    instruments.mount_instrument(store, actor=ACTOR, code="cam-1", telescope_code="tel-1")
    people.create_institution(store, actor=ACTOR, code="inst-a", name="I")
    people.create_investigator(
        store,
        actor=ACTOR,
        code="pi-1",
        institution_code="inst-a",
        full_name="P",
        email="p@example.org",
        role="principal-investigator",
    )
    people.create_investigator(
        store,
        actor=ACTOR,
        code="rev-1",
        institution_code="inst-a",
        full_name="R",
        email="r@example.org",
        role="observer",
    )
    cycles.create_cycle(
        store,
        actor=ACTOR,
        code="cyc-1",
        name="2027A",
        starts_on="2027-01-01",
        ends_on="2035-01-01",
        min_reviews=1,
        max_requested_hours="100000",
    )
    cycles.set_cycle_status(store, actor=ACTOR, code="cyc-1", status="open")
    proposals.create_proposal(
        store,
        actor=ACTOR,
        code="prop-1",
        cycle_code="cyc-1",
        pi_code="pi-1",
        title="T",
        abstract="A",
        science_category="stellar",
        requested_hours="100000",
    )
    proposals.submit_proposal(store, actor=ACTOR, code="prop-1")
    cycles.set_cycle_status(store, actor=ACTOR, code="cyc-1", status="review")
    reviews.add_review(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        reviewer_code="rev-1",
        score=9,
        recommendation="accept",
    )
    proposals.decide_proposal(store, actor=ACTOR, code="prop-1", decision="accepted")
    allocation = allocations.award_allocation(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        telescope_code="tel-1",
        allocated_hours="100000",
    )
    targets.create_target(
        store,
        actor=ACTOR,
        code="m31",
        name="M31",
        object_type="galaxy",
        ra_deg=10.0,
        dec_deg=41.0,
    )
    base = datetime(2027, 1, 1, 20, tzinfo=timezone.utc)
    with store.transaction():
        for index in range(count):
            start = base + timedelta(days=index)
            code = f"run-{index}"
            runs.create_run(
                store,
                actor=ACTOR,
                code=code,
                allocation_id=int(allocation["id"]),
                telescope_code="tel-1",
                instrument_code="cam-1",
                observer_code="pi-1",
                starts_at=_fmt(start),
                ends_at=_fmt(start + timedelta(hours=1)),
            )
            run_targets.add_run_target(
                store,
                actor=ACTOR,
                run_code=code,
                target_code="m31",
                sequence=1,
                planned_minutes=60,
            )
            exposures.create_exposure(
                store,
                actor=ACTOR,
                run_code=code,
                target_code="m31",
                instrument_code="cam-1",
                started_at=_fmt(start + timedelta(minutes=5)),
                duration_seconds=600,
                filter_name="V",
            )


def test_reports_at_seed_scale() -> None:
    with Store(":memory:") as store:
        seed_bulk(store)
        utilisation = utilisation_report(store)
        assert utilisation["totals"]["total_runs"] == COUNT  # type: ignore[index]
        assert utilisation["totals"]["scheduled_minutes"] == COUNT * 60  # type: ignore[index]
        assert utilisation["totals"]["allocated_minutes"] == 100000 * 60  # type: ignore[index]
        assert utilisation["by_telescope"]["total"] == 1  # type: ignore[index]
        observers = observers_report(store)
        assert observers["totals"]["runs"] == COUNT  # type: ignore[index]
        proposals_totals = proposals_report(store)["totals"]
        assert proposals_totals["accepted_proposals"] == 1  # type: ignore[index]
        assert archive_report(store)["totals"]["products"] == 0  # type: ignore[index]
        assert billing_report(store)["totals"]["invoiced_cents"] == 0  # type: ignore[index]
        assert safety_report(store)["totals"]["incidents"] == 0  # type: ignore[index]
        # A one-year slice is exact too: 2027 has 365 run days.
        year = utilisation_report(store, window=ReportWindow("2027-01-01", "2027-12-31"))
        assert year["totals"]["total_runs"] == 365  # type: ignore[index]
