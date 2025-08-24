"""One hand-computed scenario shared by every report test.

Two sites/telescopes, two cycles, proposals in every decision state,
runs in every status across March/April 2027, products, invoices,
credits, programs, and safety records. Rows are inserted directly with
explicit timestamps (values a domain creator would accept) so report
aggregates can be asserted against arithmetic done by hand here:

- Awarded allocations: 480 (prop-1/tel-1) + 120 (prop-1/tel-2) + 180
  (prop-4/tel-2) = 780 minutes; a declined 60 and an expired 60 hold
  nothing.
- Runs: completed 150 + 180 actual minutes, weather-lost 120, cancelled
  60, scheduled 120 + 120, in-progress 60 (7 runs, 4 terminal).

Each table is declared once as column names plus row tuples; shared or
derived values ride along as ``common`` (a callable receives the row).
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
            f"INSERT INTO {table}({columns}) VALUES ({marks})",  # noqa: S608 - test-only seed tables/columns declared in this module
            tuple(row.values()),
        )

    def rows(table: str, columns: str, data: tuple[tuple[Any, ...], ...], **common: Any) -> None:
        for values in data:
            row = dict(zip(columns.split(), values, strict=True))
            row.update(
                {key: value(row) if callable(value) else value for key, value in common.items()}
            )
            ins(table, **row)

    with store.transaction():
        rows(
            "sites",
            "code name",
            (("site-a", "Site A"), ("site-b", "Site B")),
            latitude_deg=-30.0,
            longitude_deg=-70.0,
            elevation_m=2000,
        )
        rows(
            "telescopes",
            "code site_code",
            (("tel-1", "site-a"), ("tel-2", "site-b")),
            name=lambda row: row["code"],
            aperture_m=2.0,
            focal_ratio=8.0,
            mount_type="equatorial",
            hourly_rate_cents=12000,
        )
        rows(
            "instruments",
            "code telescope_code",
            (("cam-1", "tel-1"), ("cam-2", "tel-2")),
            name=lambda row: row["code"],
            kind="imager",
            status="mounted",
        )
        rows("institutions", "code", (("inst-a",), ("inst-b",)), name=lambda row: row["code"])
        rows(
            "investigators",
            "code institution_code role",
            (
                ("pi-1", "inst-a", "principal-investigator"),
                ("pi-2", "inst-b", "principal-investigator"),
                ("co-1", "inst-a", "co-investigator"),
                ("rev-1", "inst-b", "observer"),
            ),
            full_name=lambda row: row["code"],
            email=lambda row: f"{row['code']}@example.org",
        )
        rows(
            "observing_cycles",
            "code name starts_on ends_on status",
            (
                ("cyc-1", "2027A", "2027-02-01", "2027-07-31", "closed"),
                ("cyc-2", "2027B", "2027-08-01", "2028-01-31", "review"),
            ),
            min_reviews=1,
            max_requested_minutes=60000,
        )
        rows(
            "proposals",
            "code cycle_code pi_code science_category requested_minutes status"
            " submitted_at decided_at created_at",
            (
                (
                    "prop-1",
                    "cyc-1",
                    "pi-1",
                    "exoplanets",
                    600,
                    "accepted",
                    "2027-02-01T00:00:00Z",
                    "2027-02-20T00:00:00Z",
                    "2027-01-20T00:00:00Z",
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
                    "2027-01-21T00:00:00Z",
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
                    "2027-01-22T00:00:00Z",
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
                    "2027-02-15T00:00:00Z",
                ),
                (
                    "prop-5",
                    "cyc-2",
                    "pi-1",
                    "stellar",
                    60,
                    "draft",
                    None,
                    None,
                    "2027-03-05T00:00:00Z",
                ),
                (
                    "prop-6",
                    "cyc-1",
                    "pi-2",
                    "cosmology",
                    90,
                    "withdrawn",
                    "2027-02-04T00:00:00Z",
                    None,
                    "2027-01-23T00:00:00Z",
                ),
            ),
            title=lambda row: row["code"],
            abstract="We observe.",
        )
        rows(
            "proposal_co_investigators",
            "proposal_code investigator_code",
            (("prop-1", "co-1"), ("prop-4", "pi-1")),
        )
        rows(
            "reviews",
            "proposal_code reviewer_code score created_at",
            (
                ("prop-1", "rev-1", 9, "2027-02-10T00:00:00Z"),
                ("prop-1", "pi-2", 7, "2027-02-10T00:00:00Z"),
                ("prop-2", "rev-1", 4, "2027-02-10T00:00:00Z"),
                ("prop-3", "rev-1", 8, "2027-02-10T00:00:00Z"),
                ("prop-4", "rev-1", 10, "2027-03-10T00:00:00Z"),
                ("prop-4", "co-1", 6, "2027-03-10T00:00:00Z"),
            ),
            recommendation="accept",
        )
        rows(
            "allocations",
            "id proposal_code telescope_code allocated_minutes status created_at",
            (
                (1, "prop-1", "tel-1", 480, "awarded", "2027-02-21T00:00:00Z"),
                (2, "prop-1", "tel-2", 120, "awarded", "2027-02-21T00:00:00Z"),
                (3, "prop-4", "tel-2", 180, "awarded", "2027-03-21T00:00:00Z"),
                (4, "prop-2", "tel-1", 60, "declined", "2027-02-21T00:00:00Z"),
                (5, "prop-4", "tel-1", 60, "expired", "2027-03-21T00:00:00Z"),
            ),
        )
        rows(
            "targets",
            "code",
            (("m31",), ("m42",)),
            name=lambda row: row["code"],
            ra_deg=10.0,
            dec_deg=41.0,
            object_type="galaxy",
        )
        rows(
            "observing_runs",
            "code allocation_id telescope_code instrument_code observer_code"
            " starts_at ends_at status actual_minutes",
            (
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
            ),
        )
        rows(
            "run_targets",
            "run_code target_code sequence status",
            (
                ("run-1", "m31", 1, "observed"),
                ("run-1", "m42", 2, "observed"),
                ("run-4", "m31", 1, "planned"),
                ("run-5", "m31", 1, "observed"),
                ("run-6", "m42", 1, "planned"),
            ),
            planned_minutes=60,
        )
        rows(
            "exposures",
            "id run_code target_code instrument_code started_at",
            (
                (1, "run-1", "m31", "cam-1", "2027-03-01T20:05:00Z"),
                (2, "run-1", "m42", "cam-1", "2027-03-01T21:05:00Z"),
                (3, "run-5", "m31", "cam-2", "2027-04-01T20:05:00Z"),
            ),
            duration_seconds=600,
            filter_name="V",
            readout_mode="slow",
            status="captured",
        )
        _seed_archive(rows)
        _seed_billing(rows)
        _seed_safety(rows)


def _seed_archive(rows: Any) -> None:
    rows(
        "archive_locations",
        "code name medium capacity_bytes used_bytes",
        (("tape-1", "Tape", "tape", 10000, 1000), ("disk-1", "Disk", "disk", 5000, 2000)),
    )
    products = (
        # code, type, status, bytes, proprietary_until, location, created
        ("prod-1", "raw", "archived", 1000, "2027-12-31", "tape-1", "2027-03-05T00:00:00Z"),
        ("prod-2", "reduced", "validated", 500, None, None, "2027-03-20T00:00:00Z"),
        ("prod-3", "raw", "archived", 2000, "2027-01-01", "disk-1", "2027-04-02T00:00:00Z"),
        ("prod-4", "catalogue", "withdrawn", 300, "2028-01-01", None, "2027-04-15T00:00:00Z"),
        ("prod-5", "spectrum", "produced", 700, "2027-12-31", None, "2027-04-20T00:00:00Z"),
    )
    rows(
        "data_products",
        "code product_type status size_bytes proprietary_until archive_location_code created_at",
        products,
        pipeline_name="pipe",
        pipeline_version="1",
        file_path=lambda row: f"{row['code']}.fits",
        checksum_sha256=lambda row: f"{int(row['code'].split('-')[1]):064x}",
        archived_at=lambda row: row["created_at"] if row["status"] == "archived" else None,
        created_by="ops",
    )


def _seed_billing(rows: Any) -> None:
    invoices = (
        # code, institution, status, total, issued, due
        ("inv-1", "inst-a", "issued", 10000, "2027-03-01", "2027-03-31"),
        ("inv-2", "inst-a", "paid", 5000, "2027-03-15", "2027-04-15"),
        ("inv-3", "inst-b", "issued", 8000, "2027-04-01", "2027-04-30"),
        ("inv-4", "inst-b", "draft", 999, None, None),
        ("inv-5", "inst-a", "void", 777, None, None),
    )
    rows(
        "invoices",
        "code institution_code status total_cents issued_on due_on",
        invoices,
        subtotal_cents=lambda row: row["total_cents"],
    )
    rows(
        "invoice_lines",
        "invoice_code unit_price_cents amount_cents",
        tuple((code, total, total) for code, _inst, _status, total, _i, _d in invoices),
        description="time",
        line_kind="quantity",
        quantity=1,
    )
    rows(
        "invoice_payments",
        "invoice_code amount_cents paid_on",
        (
            ("inv-1", 4000, "2027-03-10"),
            ("inv-1", 1000, "2027-04-05"),
            ("inv-2", 5000, "2027-03-20"),
        ),
        method="bank-transfer",
        actor="ops",
    )
    rows("credit_accounts", "institution_code balance_minutes", (("inst-a", 390), ("inst-b", 60)))
    rows(
        "credit_transactions",
        "institution_code delta_minutes kind created_at",
        (
            ("inst-a", 600, "grant", "2027-03-01T00:00:00Z"),
            ("inst-a", 300, "purchase", "2027-03-02T00:00:00Z"),
            ("inst-a", -480, "allocation-charge", "2027-03-03T00:00:00Z"),
            ("inst-a", 60, "refund", "2027-04-01T00:00:00Z"),
            ("inst-a", -30, "adjustment", "2027-04-02T00:00:00Z"),
            ("inst-a", -60, "expiry", "2027-04-03T00:00:00Z"),
            ("inst-b", 240, "grant", "2027-04-01T00:00:00Z"),
            ("inst-b", -180, "allocation-charge", "2027-04-02T00:00:00Z"),
        ),
        actor="ops",
    )
    rows(
        "visitor_programs",
        "code site_code name kind status starts_at ends_at capacity ticket_price_cents",
        (
            (
                "prog-1",
                "site-a",
                "Public Night",
                "public-night",
                "open",
                "2027-03-10T20:00:00Z",
                "2027-03-10T23:00:00Z",
                40,
                1250,
            ),
            (
                "prog-2",
                "site-b",
                "Lecture",
                "lecture",
                "completed",
                "2027-04-10T20:00:00Z",
                "2027-04-10T22:00:00Z",
                20,
                1000,
            ),
        ),
    )
    rows(
        "bookings",
        "code program_code party_size status amount_cents refund_cents",
        (
            ("bk-1", "prog-1", 2, "confirmed", 2500, 0),
            ("bk-2", "prog-1", 1, "checked-in", 1250, 0),
            ("bk-3", "prog-1", 2, "cancelled", 2500, 2500),
            ("bk-4", "prog-1", 1, "waitlisted", 1250, 0),
            ("bk-5", "prog-2", 1, "no-show", 1000, 0),
            ("bk-6", "prog-2", 1, "cancelled", 1000, 1000),
            ("bk-7", "prog-2", 2, "checked-in", 2000, 0),
        ),
        visitor_name=lambda row: row["code"],
        visitor_email=lambda row: f"{row['code']}@example.org",
    )


def _seed_safety(rows: Any) -> None:
    rows(
        "incidents",
        "code scope_type scope_code severity status occurred_at",
        (
            ("inc-1", "telescope", "tel-1", "major", "open", "2027-03-05T00:00:00Z"),
            ("inc-2", "site", "site-a", "minor", "resolved", "2027-03-06T00:00:00Z"),
            ("inc-3", "instrument", "cam-1", "critical", "investigating", "2027-04-01T00:00:00Z"),
            ("inc-4", "telescope", "tel-2", "major", "closed", "2027-04-02T00:00:00Z"),
        ),
        title=lambda row: row["code"],
        reported_by="ops",
        resolved_at=lambda row: (
            row["occurred_at"] if row["status"] in ("resolved", "closed") else None
        ),
        resolution=lambda row: "fixed" if row["status"] in ("resolved", "closed") else "",
    )
    rows(
        "safety_interlocks",
        "code scope_type scope_code interlock_type status engaged_at released_at",
        (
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
        ),
        reason="safety",
        engaged_by="ops-a",
        released_by=lambda row: "ops-b" if row["released_at"] else None,
        release_reason=lambda row: "clear" if row["released_at"] else "",
    )
    rows(
        "maintenance_windows",
        "code scope_type scope_code kind status starts_at ends_at",
        (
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
        ),
        completed_at=lambda row: row["ends_at"] if row["status"] == "completed" else None,
    )
    rows(
        "site_conditions",
        "site_code",
        (("site-a",),),
        max_wind_tenths=150,
        max_humidity_percent=85,
        min_temperature_tenths=-100,
        max_temperature_tenths=300,
        max_reading_age_minutes=180,
    )
    rows(
        "environmental_readings",
        "site_code recorded_at temperature_tenths humidity_percent wind_speed_tenths",
        (
            ("site-a", "2027-03-01T19:00:00Z", 100, 90, 160),
            ("site-a", "2027-03-02T19:00:00Z", 310, 50, 100),
            ("site-a", "2027-03-03T19:00:00Z", 300, 85, 150),
            ("site-b", "2027-04-01T19:00:00Z", 0, 40, 200),
            ("site-b", "2027-04-02T19:00:00Z", -110, 40, 100),
        ),
        wind_direction_deg=270,
        pressure_tenths=7800,
    )
