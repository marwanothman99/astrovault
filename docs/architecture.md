# Architecture

Astrovault is layered so each rule has exactly one home:

1. **Declarations** (`declarations.py`) — closed vocabularies: statuses,
   kinds, mount types, and allowed state transitions. Domain validation and
   CLI choices both read these tuples, so they cannot drift.
2. **Store** (`store.py`, `schema.py`) — SQLite connection, append-only
   migrations, transactions, and the audit write. The database file is kept
   at `0600` (a pre-existing file with looser permissions is tightened on
   open, sidecars included); foreign keys are on; WAL mode with a busy
   timeout.
3. **Domain** (`sites.py`, `telescopes.py`, `instruments.py`, `people.py`,
   `cycles.py`, `proposals.py`, `reviews.py`, `allocations.py`,
   `targets.py`, `coordinates.py`, `runs.py`, `run_lifecycle.py`,
   `run_targets.py`, `schedule.py`) —
   validation, cross-entity rules, conflict detection, and state
   transitions. Domain functions take the store and a required actor for
   mutations, and return plain row dictionaries. Status changes all flow
   through one `registry_common.set_status` helper driven by the declared
   transition tables, with guard callbacks for cross-entity vetoes
   (decommissioning a site that still hosts telescopes, and so on).
4. **CLI** (`cli.py`, `cli_*.py`) — parse, call, format. Handlers contain no
   business rules. Commands are declared as `cli_common.Command` specs
   (name, help, arguments, domain function, field mapping) and the handler
   plumbing is generated once in `cli_common.py`; per-entity modules hold
   declarations only. A handler returns `(payload, kind)` and may add an
   exit code for a negative-but-answered result (degraded health).
   `render.py` formats rows as text or JSON and derives nothing.
5. **Observability** (`structured_log.py`, `metrics.py`, `health.py`) —
   opt-in JSON-lines command logging, set-based counts by status, and a
   health report that runs `integrity_check` and `foreign_key_check`,
   confirms schema currency, and reports the journal mode. Logging never
   includes actor, paths, or record contents.

## Transactions

`Store.transaction()` issues `BEGIN IMMEDIATE`; nested calls join the outer
transaction and only the outermost commits. Check-then-write rules therefore
re-read state inside the write lock, and the audit entry commits or rolls
back together with the mutation it describes. A crash mid-operation leaves
neither half behind; failure-injection tests pin this behaviour.

## Migrations

`schema.py` holds an append-only tuple of `(version, statements)`. The
store checks that applied versions are contiguous from 1 and applies each
pending migration atomically, recording it in `schema_migrations`. Released
migrations are never edited; new structure is a new entry. Migrations that
rebuild a table (migration 3 retyping float hours to integer minutes) run
with foreign keys disabled around the transaction and a
`foreign_key_check` before commit — the documented SQLite procedure.

## Exact time and money

Durations and requested/allocated time are integer minutes in the schema
and in every comparison; there is no float arithmetic and no epsilon.
Decimal hours enter as text and are parsed with `Decimal`
(`parse_hours_to_minutes`), refusing anything that is not a whole number of
minutes. Money is integer cents (`parse_money_cents` refuses fractional
cents); a telescope's `hourly_rate_cents` (0 = not charged) prices
allocations and runs with round-half-even cent arithmetic
(`estimated_cost_cents`). Migration 3 backfilled legacy float hours with
`CAST(hours * 60 + 0.5 AS INTEGER)` (round-half-up on the stored positive
float) and dropped the float columns.

## Errors

`errors.py` defines typed errors with stable codes and the exit status each
maps to: validation and environment problems exit 2; not-found, conflict,
invalid-state, and permission failures exit 1. The CLI prints
`error [code]: message` (or JSON) to stderr and returns that status.

## Queries

List endpoints are set-based: nullable bound filter parameters, escaped
LIKE search, and a separate `COUNT(*)` for the total, with validated
limit/offset paging. The one extra list filter is a typed
`(column, value)` equality pair checked against a static column allowlist
with the value always bound — callers cannot pass raw SQL fragments, and
table/column identifiers only ever come from the allowlist frozensets.
No query runs inside a loop over rows, and aggregates (allocation sums,
review counts, metrics) are computed by SQL rather than by loading tables
into Python.

## Proposal round rules

Segregation of duties and the allocation cap are rules that must hold
under concurrency, so they re-read inside `BEGIN IMMEDIATE`: a review
checks the reviewer against the PI and co-investigator list, and an award
re-sums awarded minutes before inserting. The database backs them up with
a unique `(proposal, reviewer)` constraint and CHECK constraints on
minutes and scores. Two-writer race tests pin both the award cap and the
run slot.

## Observing run rules

Run creation re-reads, inside the write transaction: the allocation (must
be awarded, must be for this telescope), the instrument (must currently be
mounted on this telescope), overlap against non-cancelled runs for the
telescope, instrument, and observer (adjacency allowed; weather-lost runs
still block their slot), and allocation accounting — scheduled/in-progress
runs consume planned duration, completed runs actual minutes, cancelled
and weather-lost runs nothing. Completing a run re-checks the cap with the
actual figure. Target plans change only while a run is scheduled; outcomes
are marked while it is in progress. The night schedule aggregates one
site's UTC date set-based in SQL.
