# Architecture

Astrovault is layered so each rule has exactly one home:

1. **Declarations** (`declarations.py`) — closed vocabularies: statuses,
   kinds, mount types, and allowed state transitions. Domain validation and
   CLI choices both read these tuples, so they cannot drift.
2. **Store** (`store.py`, `schema.py`) — SQLite connection, append-only
   migrations, transactions, and the audit write. The database file is
   created `0600`; foreign keys are on; WAL mode with a busy timeout.
3. **Domain** (`sites.py`, `telescopes.py`, `instruments.py`, `people.py`,
   `cycles.py`, `proposals.py`, `reviews.py`, `allocations.py`) —
   validation, cross-entity rules, conflict detection, and state
   transitions. Domain functions take the store and a required actor for
   mutations, and return plain row dictionaries. Status changes all flow
   through one `registry_common.set_status` helper driven by the declared
   transition tables, with guard callbacks for cross-entity vetoes
   (decommissioning a site that still hosts telescopes, and so on).
4. **CLI** (`cli.py`, `cli_*.py`) — parse, call, format. Handlers contain no
   business rules. `cli_common.py` registers the repeated
   show/list/status shapes; `render.py` formats rows as text or JSON and
   derives nothing.
5. **Observability** (`structured_log.py`, `metrics.py`, `health.py`) —
   opt-in JSON-lines command logging, set-based counts by status, and the
   health report. Logging never includes actor, paths, or record contents.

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
migrations are never edited; new structure is a new entry.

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

Segregation of duties and the allocation cap are the two rules that must
hold under concurrency, so both re-read inside `BEGIN IMMEDIATE`: a review
checks the reviewer against the PI and co-investigator list, and an award
re-sums awarded hours before inserting. The database backs them up with a
unique `(proposal, reviewer)` constraint and CHECK constraints on hours
and scores.
