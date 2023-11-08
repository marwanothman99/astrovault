"""Migration data, version 6: visitor programs, credits, and invoicing.

Append-only: released migrations are never edited; new structure arrives
as a new entry here or in the next era module. See ``schema.py``.

Money is integer USD cents everywhere (ticket prices, booking amounts and
refunds, invoice lines, tax, totals, payments); allocation credits are
integer minutes in an append-only ledger whose sum must equal the stored
account balance. An invoice's ``overdue`` state is derived from its due
date and outstanding amount, never stored, so the status CHECK lists only
the four stored states. A visitor program's ``full`` status is stored but
maintained by the booking rules, not set by hand.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

COMMERCE_MIGRATIONS: tuple[Migration, ...] = (
    (
        6,
        (
            """
            CREATE TABLE visitor_programs (
                code TEXT PRIMARY KEY,
                site_code TEXT NOT NULL REFERENCES sites(code),
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                capacity INTEGER NOT NULL,
                ticket_price_cents INTEGER NOT NULL DEFAULT 0,
                guide_code TEXT REFERENCES investigators(code),
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (ends_at > starts_at),
                CHECK (capacity > 0),
                CHECK (ticket_price_cents >= 0),
                CHECK (status IN ('draft', 'open', 'full', 'completed', 'cancelled'))
            )
            """,
            "CREATE INDEX programs_site_idx ON visitor_programs(site_code, status, starts_at)",
            "CREATE INDEX programs_status_idx ON visitor_programs(status, starts_at)",
            """
            CREATE TABLE bookings (
                code TEXT PRIMARY KEY,
                program_code TEXT NOT NULL REFERENCES visitor_programs(code),
                visitor_name TEXT NOT NULL,
                visitor_email TEXT NOT NULL,
                party_size INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'confirmed',
                amount_cents INTEGER NOT NULL DEFAULT 0,
                refund_cents INTEGER NOT NULL DEFAULT 0,
                checked_in_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (party_size > 0),
                CHECK (amount_cents >= 0),
                CHECK (refund_cents >= 0 AND refund_cents <= amount_cents),
                CHECK (status IN ('confirmed', 'waitlisted', 'cancelled',
                                  'checked-in', 'no-show'))
            )
            """,
            "CREATE INDEX bookings_program_idx ON bookings(program_code, status, code)",
            "CREATE INDEX bookings_email_idx ON bookings(visitor_email)",
            """
            CREATE TABLE credit_accounts (
                institution_code TEXT PRIMARY KEY REFERENCES institutions(code),
                balance_minutes INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (balance_minutes >= 0)
            )
            """,
            """
            CREATE TABLE credit_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institution_code TEXT NOT NULL REFERENCES institutions(code),
                delta_minutes INTEGER NOT NULL,
                kind TEXT NOT NULL,
                reference TEXT NOT NULL DEFAULT '',
                reason TEXT NOT NULL DEFAULT '',
                actor TEXT NOT NULL,
                created_at TEXT NOT NULL,
                CHECK (delta_minutes != 0),
                CHECK (kind IN ('grant', 'purchase', 'allocation-charge',
                                'refund', 'adjustment', 'expiry'))
            )
            """,
            "CREATE INDEX credit_tx_institution_idx "
            "ON credit_transactions(institution_code, id)",
            # Allocation charging: which institution paid, how many minutes
            # were actually debited (0 when awarded unfunded), whether the
            # award was recorded unfunded, and whether a decline/expiry has
            # already refunded the debit. Pre-existing awards charge nobody.
            "ALTER TABLE allocations ADD COLUMN credit_institution_code TEXT "
            "REFERENCES institutions(code)",
            "ALTER TABLE allocations ADD COLUMN charged_minutes INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE allocations ADD COLUMN charge_unfunded INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE allocations ADD COLUMN credit_refunded INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE invoices (
                code TEXT PRIMARY KEY,
                institution_code TEXT NOT NULL REFERENCES institutions(code),
                status TEXT NOT NULL DEFAULT 'draft',
                currency TEXT NOT NULL DEFAULT 'USD',
                issued_on TEXT,
                due_on TEXT,
                tax_rate_basis_points INTEGER NOT NULL DEFAULT 0,
                subtotal_cents INTEGER NOT NULL DEFAULT 0,
                tax_cents INTEGER NOT NULL DEFAULT 0,
                total_cents INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('draft', 'issued', 'paid', 'void')),
                CHECK (currency = 'USD'),
                CHECK (due_on IS NULL OR issued_on IS NULL OR due_on >= issued_on),
                CHECK (tax_rate_basis_points BETWEEN 0 AND 10000),
                CHECK (subtotal_cents >= 0 AND tax_cents >= 0 AND total_cents >= 0),
                CHECK (total_cents = subtotal_cents + tax_cents)
            )
            """,
            "CREATE INDEX invoices_institution_idx ON invoices(institution_code, status)",
            "CREATE INDEX invoices_due_idx ON invoices(status, due_on)",
            """
            CREATE TABLE invoice_lines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                invoice_code TEXT NOT NULL REFERENCES invoices(code),
                description TEXT NOT NULL,
                line_kind TEXT NOT NULL,
                quantity INTEGER,
                quantity_minutes INTEGER,
                unit_price_cents INTEGER NOT NULL,
                amount_cents INTEGER NOT NULL,
                source_type TEXT,
                source_code TEXT,
                created_at TEXT NOT NULL,
                CHECK (line_kind IN ('quantity', 'minutes')),
                CHECK (unit_price_cents >= 0 AND amount_cents >= 0),
                CHECK ((line_kind = 'quantity' AND quantity > 0
                        AND quantity_minutes IS NULL)
                       OR (line_kind = 'minutes' AND quantity_minutes > 0
                           AND quantity IS NULL)),
                CHECK (source_type IS NULL
                       OR source_type IN ('allocation', 'run', 'program'))
            )
            """,
            "CREATE INDEX invoice_lines_invoice_idx ON invoice_lines(invoice_code, id)",
            """
            CREATE TABLE invoice_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                invoice_code TEXT NOT NULL REFERENCES invoices(code),
                amount_cents INTEGER NOT NULL,
                paid_on TEXT NOT NULL,
                method TEXT NOT NULL,
                reference TEXT NOT NULL DEFAULT '',
                actor TEXT NOT NULL,
                created_at TEXT NOT NULL,
                CHECK (amount_cents > 0),
                CHECK (method IN ('bank-transfer', 'card', 'cash', 'credit'))
            )
            """,
            "CREATE INDEX invoice_payments_invoice_idx ON invoice_payments(invoice_code, id)",
        ),
    ),
)
