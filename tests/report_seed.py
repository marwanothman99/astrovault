"""One hand-computed scenario shared by every report test.

Two sites/telescopes, two cycles, proposals in every decision state,
runs in every status across March/April 2027, products, invoices,
credits, programs, and safety records. Rows are inserted directly with
explicit timestamps (values a domain creator would accept) so report
aggregates can be asserted against arithmetic done by hand here:

- Awarded allocations: 480 (p1/tel-1) + 120 (p1/tel-2) + 180 (p4/tel-2)
  = 780 minutes; a declined 60 and an expired 60 hold nothing.
- Runs: completed 150 + 180 actual minutes, weather-lost 120, cancelled
  60, scheduled 120 + 120, in-progress 60 (7 runs, 4 terminal).
"""

from __future__ import annotations

from typing import Any

from astrovault.store import Store

STAMP = "2027-01-15T00:00:00Z"
_NO_UPDATED = {
    "proposal_co_investigators",
    "reviews",
    "credit_transactions",
    "invoice_payments",
    "environmental_readings",
    "invoice_lines",
}


def seed_report_scenario(store: Store) -> None:
    def ins(table: str, **row: Any) -> None:
        row.setdefault("created_at", STAMP)
        if table not in _NO_UPDATED:
            row.setdefault("updated_at", row["created_at"])
        columns = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        store.conn.execute(
            f"INSERT INTO {table}({columns}) VALUES ({marks})",  # noqa: S608
            tuple(row.values()),
        )

    with store.transaction():
        for code, name in (("site-a", "Site A"), ("site-b", "Site B")):
            ins(
                "sites",
                code=code,
                name=name,
                latitude_deg=-30.0,
                longitude_deg=-70.0,
                elevation_m=2000,
            )
        for code, site in (("tel-1", "site-a"), ("tel-2", "site-b")):
            ins(
                "telescopes",
                code=code,
                site_code=site,
                name=code,
                aperture_m=2.0,
                focal_ratio=8.0,
                mount_type="equatorial",
                hourly_rate_cents=12000,
            )
        for code, tel in (("cam-1", "tel-1"), ("cam-2", "tel-2")):
            ins(
                "instruments",
                code=code,
                telescope_code=tel,
                name=code,
                kind="imager",
                status="mounted",
            )
        for code in ("inst-a", "inst-b"):
            ins("institutions", code=code, name=code)
        for code, inst, role in (
            ("pi-1", "inst-a", "principal-investigator"),
            ("pi-2", "inst-b", "principal-investigator"),
            ("co-1", "inst-a", "co-investigator"),
            ("rev-1", "inst-b", "observer"),
        ):
            ins(
                "investigators",
                code=code,
                institution_code=inst,
                full_name=code,
                email=f"{code}@example.org",
                role=role,
            )
        ins(
            "observing_cycles",
            code="cyc-1",
            name="2027A",
            starts_on="2027-02-01",
            ends_on="2027-07-31",
            status="closed",
            min_reviews=1,
            max_requested_minutes=60000,
        )
        ins(
            "observing_cycles",
            code="cyc-2",
            name="2027B",
            starts_on="2027-08-01",
            ends_on="2028-01-31",
            status="review",
            min_reviews=1,
            max_requested_minutes=60000,
        )
        proposals = (
            # code, cycle, pi, category, requested, status, submitted, decided
            (
                "prop-1",
                "cyc-1",
                "pi-1",
                "exoplanets",
                600,
                "accepted",
                "2027-02-01T00:00:00Z",
                "2027-02-20T00:00:00Z",
            ),
            (
                "prop-2",
                "cyc-1",
                "pi-2",
                "stellar",
                300,
                "rejected",
                "2027-02-02T00:00:00Z",
                "2027-02-20T00:00:00Z",
            ),
            (
                "prop-3",
                "cyc-1",
                "pi-1",
                "exoplanets",
                120,
                "under_review",
                "2027-02-03T00:00:00Z",
                None,
            ),
            (
                "prop-4",
                "cyc-2",
                "pi-2",
                "galactic",
                240,
                "accepted",
                "2027-03-01T00:00:00Z",
                "2027-03-20T00:00:00Z",
            ),
            ("prop-5", "cyc-2", "pi-1", "stellar", 60, "draft", None, None),
            ("prop-6", "cyc-1", "pi-2", "cosmology", 90, "withdrawn", "2027-02-04T00:00:00Z", None),
        )
        for code, cycle, pi, category, minutes, status, submitted, decided in proposals:
            ins(
                "proposals",
                code=code,
                cycle_code=cycle,
                pi_code=pi,
                title=code,
                abstract="We observe.",
                science_category=category,
                requested_minutes=minutes,
                status=status,
                submitted_at=submitted,
                decided_at=decided,
                created_at={
                    "prop-1": "2027-01-20T00:00:00Z",
                    "prop-2": "2027-01-21T00:00:00Z",
                    "prop-3": "2027-01-22T00:00:00Z",
                    "prop-4": "2027-02-15T00:00:00Z",
                    "prop-5": "2027-03-05T00:00:00Z",
                    "prop-6": "2027-01-23T00:00:00Z",
                }[code],
            )
        ins("proposal_co_investigators", proposal_code="prop-1", investigator_code="co-1")
        ins("proposal_co_investigators", proposal_code="prop-4", investigator_code="pi-1")
        for proposal, reviewer, score in (
            ("prop-1", "rev-1", 9),
            ("prop-1", "pi-2", 7),
            ("prop-2", "rev-1", 4),
            ("prop-3", "rev-1", 8),
            ("prop-4", "rev-1", 10),
            ("prop-4", "co-1", 6),
        ):
            ins(
                "reviews",
                proposal_code=proposal,
                reviewer_code=reviewer,
                score=score,
                recommendation="accept",
                created_at="2027-03-10T00:00:00Z"
                if proposal == "prop-4"
                else "2027-02-10T00:00:00Z",
            )
        allocations = (
            (1, "prop-1", "tel-1", 480, "awarded"),
            (2, "prop-1", "tel-2", 120, "awarded"),
            (3, "prop-4", "tel-2", 180, "awarded"),
            (4, "prop-2", "tel-1", 60, "declined"),
            (5, "prop-4", "tel-1", 60, "expired"),
        )
        for ident, proposal, tel, minutes, status in allocations:
            ins(
                "allocations",
                id=ident,
                proposal_code=proposal,
                telescope_code=tel,
                allocated_minutes=minutes,
                status=status,
                created_at="2027-03-21T00:00:00Z" if ident in (3, 5) else "2027-02-21T00:00:00Z",
            )
        for code in ("m31", "m42"):
            ins("targets", code=code, name=code, ra_deg=10.0, dec_deg=41.0, object_type="galaxy")
        runs = (
            # code, allocation, telescope, instrument, observer, start, end, status, actual
            (
                "run-1",
                1,
                "tel-1",
                "cam-1",
                "pi-1",
                "2027-03-01T20:00:00Z",
                "2027-03-01T23:00:00Z",
                "completed",
                150,
            ),
            (
                "run-2",
                1,
                "tel-1",
                "cam-1",
                "pi-1",
                "2027-03-02T20:00:00Z",
                "2027-03-02T22:00:00Z",
                "weather_lost",
                None,
            ),
            (
                "run-3",
                1,
                "tel-1",
                "cam-1",
                "co-1",
                "2027-03-03T20:00:00Z",
                "2027-03-03T21:00:00Z",
                "cancelled",
                None,
            ),
            (
                "run-4",
                2,
                "tel-2",
                "cam-2",
                "pi-2",
                "2027-03-01T20:00:00Z",
                "2027-03-01T22:00:00Z",
                "scheduled",
                None,
            ),
            (
                "run-5",
                3,
                "tel-2",
                "cam-2",
                "pi-2",
                "2027-04-01T20:00:00Z",
                "2027-04-01T23:00:00Z",
                "completed",
                180,
            ),
            (
                "run-6",
                3,
                "tel-2",
                "cam-2",
                "pi-1",
                "2027-04-02T20:00:00Z",
                "2027-04-02T21:00:00Z",
                "in_progress",
                None,
            ),
            (
                "run-7",
                1,
                "tel-1",
                "cam-1",
                "co-1",
                "2027-03-31T23:00:00Z",
                "2027-04-01T01:00:00Z",
                "scheduled",
                None,
            ),
        )
        for code, alloc, tel, inst, observer, start, end, status, actual in runs:
            ins(
                "observing_runs",
                code=code,
                allocation_id=alloc,
                telescope_code=tel,
                instrument_code=inst,
                observer_code=observer,
                starts_at=start,
                ends_at=end,
                status=status,
                actual_minutes=actual,
            )
        for run, target, seq, status in (
            ("run-1", "m31", 1, "observed"),
            ("run-1", "m42", 2, "observed"),
            ("run-4", "m31", 1, "planned"),
            ("run-5", "m31", 1, "observed"),
            ("run-6", "m42", 1, "planned"),
        ):
            ins(
                "run_targets",
                run_code=run,
                target_code=target,
                sequence=seq,
                planned_minutes=60,
                status=status,
            )
        for ident, run, target, inst, start in (
            (1, "run-1", "m31", "cam-1", "2027-03-01T20:05:00Z"),
            (2, "run-1", "m42", "cam-1", "2027-03-01T21:05:00Z"),
            (3, "run-5", "m31", "cam-2", "2027-04-01T20:05:00Z"),
        ):
            ins(
                "exposures",
                id=ident,
                run_code=run,
                target_code=target,
                instrument_code=inst,
                started_at=start,
                duration_seconds=600,
                filter_name="V",
                readout_mode="slow",
                status="captured",
            )
        _seed_archive(ins)
        _seed_billing(ins)
        _seed_safety(ins)


def _seed_archive(ins: Any) -> None:
    ins(
        "archive_locations",
        code="tape-1",
        name="Tape",
        medium="tape",
        capacity_bytes=10000,
        used_bytes=1000,
    )
    ins(
        "archive_locations",
        code="disk-1",
        name="Disk",
        medium="disk",
        capacity_bytes=5000,
        used_bytes=2000,
    )
    products = (
        # code, type, status, bytes, proprietary_until, location, created
        ("prod-1", "raw", "archived", 1000, "2027-12-31", "tape-1", "2027-03-05T00:00:00Z"),
        ("prod-2", "reduced", "validated", 500, None, None, "2027-03-20T00:00:00Z"),
        ("prod-3", "raw", "archived", 2000, "2027-01-01", "disk-1", "2027-04-02T00:00:00Z"),
        ("prod-4", "catalogue", "withdrawn", 300, "2028-01-01", None, "2027-04-15T00:00:00Z"),
        ("prod-5", "spectrum", "produced", 700, "2027-12-31", None, "2027-04-20T00:00:00Z"),
    )
    for index, (code, kind, status, size, until, location, created) in enumerate(products, 1):
        ins(
            "data_products",
            code=code,
            product_type=kind,
            pipeline_name="pipe",
            pipeline_version="1",
            file_path=f"{code}.fits",
            size_bytes=size,
            checksum_sha256=f"{index:064x}",
            status=status,
            proprietary_until=until,
            archive_location_code=location,
            archived_at=created if status == "archived" else None,
            created_by="ops",
            created_at=created,
        )


def _seed_billing(ins: Any) -> None:
    invoices = (
        # code, institution, status, total, issued, due
        ("inv-1", "inst-a", "issued", 10000, "2027-03-01", "2027-03-31"),
        ("inv-2", "inst-a", "paid", 5000, "2027-03-15", "2027-04-15"),
        ("inv-3", "inst-b", "issued", 8000, "2027-04-01", "2027-04-30"),
        ("inv-4", "inst-b", "draft", 999, None, None),
        ("inv-5", "inst-a", "void", 777, None, None),
    )
    for code, inst, status, total, issued, due in invoices:
        ins(
            "invoices",
            code=code,
            institution_code=inst,
            status=status,
            issued_on=issued,
            due_on=due,
            subtotal_cents=total,
            total_cents=total,
        )
        ins(
            "invoice_lines",
            invoice_code=code,
            description="time",
            line_kind="quantity",
            quantity=1,
            unit_price_cents=total,
            amount_cents=total,
        )
    for invoice, amount, paid_on in (
        ("inv-1", 4000, "2027-03-10"),
        ("inv-1", 1000, "2027-04-05"),
        ("inv-2", 5000, "2027-03-20"),
    ):
        ins(
            "invoice_payments",
            invoice_code=invoice,
            amount_cents=amount,
            paid_on=paid_on,
            method="bank-transfer",
            actor="ops",
        )
    ins("credit_accounts", institution_code="inst-a", balance_minutes=390)
    ins("credit_accounts", institution_code="inst-b", balance_minutes=60)
    credits = (
        ("inst-a", 600, "grant", "2027-03-01T00:00:00Z"),
        ("inst-a", 300, "purchase", "2027-03-02T00:00:00Z"),
        ("inst-a", -480, "allocation-charge", "2027-03-03T00:00:00Z"),
        ("inst-a", 60, "refund", "2027-04-01T00:00:00Z"),
        ("inst-a", -30, "adjustment", "2027-04-02T00:00:00Z"),
        ("inst-a", -60, "expiry", "2027-04-03T00:00:00Z"),
        ("inst-b", 240, "grant", "2027-04-01T00:00:00Z"),
        ("inst-b", -180, "allocation-charge", "2027-04-02T00:00:00Z"),
    )
    for inst, delta, kind, created in credits:
        ins(
            "credit_transactions",
            institution_code=inst,
            delta_minutes=delta,
            kind=kind,
            actor="ops",
            created_at=created,
        )
    ins(
        "visitor_programs",
        code="prog-1",
        site_code="site-a",
        name="Public Night",
        kind="public-night",
        status="open",
        starts_at="2027-03-10T20:00:00Z",
        ends_at="2027-03-10T23:00:00Z",
        capacity=40,
        ticket_price_cents=1250,
    )
    ins(
        "visitor_programs",
        code="prog-2",
        site_code="site-b",
        name="Lecture",
        kind="lecture",
        status="completed",
        starts_at="2027-04-10T20:00:00Z",
        ends_at="2027-04-10T22:00:00Z",
        capacity=20,
        ticket_price_cents=1000,
    )
    bookings = (
        ("bk-1", "prog-1", 2, "confirmed", 2500, 0),
        ("bk-2", "prog-1", 1, "checked-in", 1250, 0),
        ("bk-3", "prog-1", 2, "cancelled", 2500, 2500),
        ("bk-4", "prog-1", 1, "waitlisted", 1250, 0),
        ("bk-5", "prog-2", 1, "no-show", 1000, 0),
        ("bk-6", "prog-2", 1, "cancelled", 1000, 1000),
        ("bk-7", "prog-2", 2, "checked-in", 2000, 0),
    )
    for code, program, party, status, amount, refund in bookings:
        ins(
            "bookings",
            code=code,
            program_code=program,
            visitor_name=code,
            visitor_email=f"{code}@example.org",
            party_size=party,
            status=status,
            amount_cents=amount,
            refund_cents=refund,
        )


def _seed_safety(ins: Any) -> None:
    incidents = (
        ("inc-1", "telescope", "tel-1", "major", "open", "2027-03-05T00:00:00Z"),
        ("inc-2", "site", "site-a", "minor", "resolved", "2027-03-06T00:00:00Z"),
        ("inc-3", "instrument", "cam-1", "critical", "investigating", "2027-04-01T00:00:00Z"),
        ("inc-4", "telescope", "tel-2", "major", "closed", "2027-04-02T00:00:00Z"),
    )
    for code, scope, asset, severity, status, occurred in incidents:
        ins(
            "incidents",
            code=code,
            scope_type=scope,
            scope_code=asset,
            severity=severity,
            status=status,
            title=code,
            reported_by="ops",
            occurred_at=occurred,
            resolved_at=occurred if status in ("resolved", "closed") else None,
            resolution="fixed" if status in ("resolved", "closed") else "",
        )
    interlocks = (
        (
            "lock-1",
            "telescope",
            "tel-1",
            "wind-limit",
            "released",
            "2027-03-01T20:00:00Z",
            "2027-03-01T22:30:00Z",
        ),
        ("lock-2", "site", "site-a", "manual-hold", "engaged", "2027-03-02T10:00:00Z", None),
        (
            "lock-3",
            "telescope",
            "tel-2",
            "dome-fault",
            "released",
            "2027-04-01T00:00:00Z",
            "2027-04-01T01:00:00Z",
        ),
    )
    for code, scope, asset, kind, status, engaged, released in interlocks:
        ins(
            "safety_interlocks",
            code=code,
            scope_type=scope,
            scope_code=asset,
            interlock_type=kind,
            status=status,
            reason="safety",
            engaged_by="ops-a",
            engaged_at=engaged,
            released_by="ops-b" if released else None,
            released_at=released,
            release_reason="clear" if released else "",
        )
    windows = (
        (
            "maint-1",
            "telescope",
            "tel-1",
            "preventive",
            "completed",
            "2027-03-10T08:00:00Z",
            "2027-03-10T16:00:00Z",
        ),
        (
            "maint-2",
            "site",
            "site-a",
            "corrective",
            "planned",
            "2027-04-05T08:00:00Z",
            "2027-04-05T12:00:00Z",
        ),
        (
            "maint-3",
            "instrument",
            "cam-1",
            "emergency",
            "active",
            "2027-04-06T08:00:00Z",
            "2027-04-06T20:00:00Z",
        ),
        (
            "maint-4",
            "telescope",
            "tel-2",
            "preventive",
            "cancelled",
            "2027-03-12T08:00:00Z",
            "2027-03-12T10:00:00Z",
        ),
    )
    for code, scope, asset, kind, status, start, end in windows:
        ins(
            "maintenance_windows",
            code=code,
            scope_type=scope,
            scope_code=asset,
            kind=kind,
            status=status,
            starts_at=start,
            ends_at=end,
            completed_at=end if status == "completed" else None,
        )
    ins(
        "site_conditions",
        site_code="site-a",
        max_wind_tenths=150,
        max_humidity_percent=85,
        min_temperature_tenths=-100,
        max_temperature_tenths=300,
        max_reading_age_minutes=180,
    )
    readings = (
        # site, recorded, temp_tenths, humidity, wind_tenths
        ("site-a", "2027-03-01T19:00:00Z", 100, 90, 160),
        ("site-a", "2027-03-02T19:00:00Z", 310, 50, 100),
        ("site-a", "2027-03-03T19:00:00Z", 300, 85, 150),
        ("site-b", "2027-04-01T19:00:00Z", 0, 40, 200),
        ("site-b", "2027-04-02T19:00:00Z", -110, 40, 100),
    )
    for site, recorded, temp, humidity, wind in readings:
        ins(
            "environmental_readings",
            site_code=site,
            recorded_at=recorded,
            temperature_tenths=temp,
            humidity_percent=humidity,
            wind_speed_tenths=wind,
            wind_direction_deg=270,
            pressure_tenths=7800,
        )
